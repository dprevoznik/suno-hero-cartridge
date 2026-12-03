#!/usr/bin/env python3
"""Inspect or install a Suno Hero build via ModRetro's official MCP tools."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
PLUGIN_CACHE = Path.home() / ".codex/plugins/cache/openai-curated-remote/modretro-chromatic"


def launcher(path):
    if path:
        return path.expanduser().resolve()
    candidates = sorted(PLUGIN_CACHE.glob("*/scripts/start-mcp.mjs"),
                        key=lambda file: file.stat().st_mtime, reverse=True)
    if not candidates:
        raise ValueError("Install the ModRetro Chromatic integration or pass --launcher.")
    return candidates[0]


class ModRetro:
    def __init__(self, process):
        self.process = process
        self.request_id = 0
        self.rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "signal-relay", "version": "1.0.0"},
        })
        self.rpc("notifications/initialized", {}, notification=True)

    def rpc(self, method, params, *, notification=False):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            self.request_id += 1
            message["id"] = self.request_id
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        if notification:
            return
        for line in self.process.stdout:
            reply = json.loads(line)
            if reply.get("id") == self.request_id:
                if "error" in reply:
                    raise ValueError(json.dumps(reply["error"]))
                return reply["result"]
        raise ValueError("ModRetro server closed before answering. Check the original operation before retrying.")

    def tool(self, name, **arguments):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        data = result.get("structuredContent")
        if result.get("isError") or not isinstance(data, dict):
            raise ValueError(json.dumps(data or result.get("content", [])))
        return data

    def settle(self, data):
        operation_id = data["operationId"]
        print(f"ModRetro operation {operation_id}", flush=True)
        while data["state"] in ("running", "queued"):
            time.sleep(1)
            data = self.tool("device", command="operation_status", operationId=operation_id)
        if data["state"] != "succeeded":
            print(json.dumps(data, indent=2))
            raise ValueError(f"ModRetro operation settled as {data['state']}. Inspect its original result before retrying.")
        return data


def list_devices(client):
    result = client.settle(client.tool("device", command="list_devices",
                                       requestId=str(uuid.uuid4())))["result"]
    for key in ("diagnostics", "unmatched", "conflicts"):
        if result.get(key):
            print(f"{key} {json.dumps(result[key])}")
    return result["devices"]


def describe(device):
    loc = device["location"]
    ports = ".".join(str(port) for port in loc["port_chain"])
    return f"Chromatic Player {device['player']:02d} (USB bus {loc['bus_id']}, port {ports})"


def inspect(client, bundle):
    bundle = bundle.resolve()
    if not bundle.is_relative_to(ROOT):
        raise ValueError("Choose a built song bundle inside the game’s project folder.")
    manifest = json.loads((bundle / "rom.json").read_text())
    titles = {"Suno-Hero.gbc": "SUNOHERO", "Signal-Relay.gbc": "SIGNALRELAY"}
    filename = manifest["file"]
    if filename not in titles:
        raise ValueError("Unknown ROM filename in the bundle manifest.")
    rom = client.tool("rom_inspect", romPath=str(bundle / filename))
    if (not rom.get("valid") or rom["mapper"] != "MBC5" or rom["title"] != titles[filename] or
            rom["sizeBytes"] != manifest["bytes"] or rom["sha256"] != manifest["sha256"]):
        raise ValueError("ROM validation or build digest mismatch. Rebuild the selected bundle.")
    return rom


def install(client, rom):
    devices = list_devices(client)
    if not devices:
        raise ValueError("No selectable Chromatic was found.")
    for index, device in enumerate(devices, 1):
        print(f"{index}. {describe(device)}")
    selected = int(input("Select the Chromatic by list number: "))
    if not 1 <= selected <= len(devices):
        raise ValueError("No matching Chromatic selection.")
    device = devices[selected - 1]
    print(f"Selected {describe(device)}")
    print(f"{rom['path']} ({rom['sizeBytes']} bytes)\nSHA-256 {rom['sha256']}")
    print("Writing erases the selected cartridge’s existing game data. Saves may be lost. No backup is made.")
    if input("Type ERASE to authorize this write: ") != "ERASE":
        print("Installation canceled.")
        return

    # Bind the write to the exact enumeration the user selected. The vendor
    # rechecks USB and rejects a changed or expired device token.
    request = str(uuid.uuid4())
    print(f"Flash request {request}", flush=True)
    outcome = client.settle(client.tool(
        "flash", romPath=rom["path"], expectedSizeBytes=rom["sizeBytes"],
        expectedSha256=rom["sha256"], deviceToken=device["deviceToken"],
        requestId=request, confirm=True,
    ))
    print(json.dumps(outcome["result"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, help="path to the official plugin's scripts/start-mcp.mjs")
    parser.add_argument("--node", default="node", help="Node.js 22+ executable")
    command = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "install"):
        command.add_parser(name).add_argument("bundle", type=Path)
    command.add_parser("devices")
    status = command.add_parser("status")
    status.add_argument("operation_id")
    status.add_argument("--request", action="store_true", help="look up by original request ID")
    args = parser.parse_args()
    try:
        env = {**os.environ, "GB_STUDIO_WORKSPACE_ROOT": str(ROOT)}
        with subprocess.Popen([args.node, str(launcher(args.launcher))], cwd=ROOT, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                              start_new_session=True) as process:
            try:
                client = ModRetro(process)
                if args.command == "status":
                    key = "requestId" if args.request else "operationId"
                    data = client.tool("device", command="operation_status", **{key: args.operation_id})
                    print(json.dumps(data, indent=2))
                elif args.command == "devices":
                    devices = list_devices(client)
                    print("\n".join(map(describe, devices)) or "No selectable Chromatic.")
                else:
                    rom = inspect(client, args.bundle)
                    if args.command == "inspect":
                        print(json.dumps(rom, indent=2))
                    else:
                        install(client, rom)
            finally:
                process.stdin.close()
    except (ValueError, OSError, KeyError, EOFError) as error:
        parser.exit(1, f"Suno Hero: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "\nInterrupted. If a write started, check the original operation ID before retrying.\n")


if __name__ == "__main__":
    main()
