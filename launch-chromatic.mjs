// Serve a built standalone cartridge in the installed ModRetro browser player.
import { createHash } from "node:crypto";
import { cp, mkdtemp, readFile, readdir, realpath, rm, stat, writeFile } from "node:fs/promises";
import { createRequire, registerHooks } from "node:module";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const project = path.dirname(fileURLToPath(import.meta.url));
const pluginCache = path.join(homedir(), ".codex/plugins/cache/openai-curated-remote/modretro-chromatic");
const toolchain = path.join(homedir(), "Library/Application Support/modretro-chromatic/toolchain/.local");
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");

async function pluginRoot() {
  if (process.env.SIGNAL_RELAY_MODRETRO_PLUGIN) {
    return realpath(process.env.SIGNAL_RELAY_MODRETRO_PLUGIN);
  }
  const candidates = await Promise.all((await readdir(pluginCache, { withFileTypes: true }))
    .filter((entry) => entry.isDirectory()).map(async (entry) => {
      const directory = path.join(pluginCache, entry.name);
      return { directory, modified: (await stat(directory)).mtimeMs };
    }));
  candidates.sort((left, right) => right.modified - left.modified);
  if (!candidates.length) throw new Error("Install the ModRetro Chromatic plugin first.");
  return realpath(candidates[0].directory);
}

async function launch() {
  const bundle = await realpath(path.resolve(project, process.argv[2] || "builds/suno-hero-cartridge"));
  const builds = path.join(project, "builds");
  if (!bundle.startsWith(builds + path.sep)) throw new Error("Select a song bundle inside builds.");
  const [manifest, chart, root] = await Promise.all([
    readFile(path.join(bundle, "rom.json"), "utf8").then(JSON.parse),
    readFile(path.join(bundle, "chart.json"), "utf8").then(JSON.parse),
    pluginRoot(),
  ]);
  const knownGames = {
    "Suno-Hero.gbc": "Suno Hero",
    "Signal-Relay.gbc": "Signal Relay",
  };
  if (!Object.hasOwn(knownGames, manifest.file)) throw new Error("Unknown ROM filename in the bundle manifest.");
  const rom = await readFile(path.join(bundle, manifest.file));
  const digest = sha256(rom);
  const brand = knownGames[manifest.file];
  const gameName = chart.title === brand ? brand : `${brand} — ${chart.title}`;
  const htmlName = gameName.replaceAll("&", "&amp;").replaceAll("<", "&lt;");
  if (manifest.sha256 !== digest || manifest.bytes !== rom.length) {
    throw new Error("The cartridge differs from its build manifest. Rebuild the song bundle.");
  }
  const installed = (relative) => pathToFileURL(path.join(root, relative)).href;
  // The packaged MCP bundles PNG support. Its standalone preview module can
  // resolve the same package from the installed GB Studio toolchain.
  const studio = path.join(toolchain, "vendor/gb-studio");
  const requireFromStudio = createRequire(path.join(studio, "package.json"));
  registerHooks({
    resolve(specifier, context, next) {
      if (specifier === "pngjs" && context.parentURL?.startsWith(installed("dist/"))) {
        return next(pathToFileURL(requireFromStudio.resolve("pngjs")).href, context);
      }
      return next(specifier, context);
    },
  });
  const [{ WebPreviewService }, { ChromaticService }, { readChromaticPackageFormat }] = await Promise.all([
    import(installed("dist/web-preview.js")),
    import(installed("dist/chromatic.js")),
    import(installed("scripts/chromatic-runtime.mjs")),
  ]);
  const exportRoot = await mkdtemp(path.join(bundle, ".chromatic-launcher-"));
  const hardware = new ChromaticService({ root });
  const preview = new WebPreviewService({
    chromatic: hardware,
    isProjectSelected: (candidate) => candidate === bundle,
  });

  try {
    const appData = path.join(studio, "appData");
    const template = path.join(appData, "webTemplates/binjgb");
    await cp(template, exportRoot, { recursive: true });
    for (const file of ["binjgb.js", "binjgb.wasm"]) {
      await cp(path.join(appData, "wasm/binjgb", file), path.join(exportRoot, "js", file));
    }
    const index = path.join(exportRoot, "index.html");
    const html = (await readFile(index, "utf8")).replaceAll("___PROJECT_NAME___", () => htmlName)
      .replaceAll("___AUTHOR___", "Daniel Prevoznik").replace(/___(?:COLORS|PROJECT)_HEAD___/g, "");
    await writeFile(index, html);
    await writeFile(path.join(exportRoot, "game.gbc"), rom);
    await writeFile(path.join(exportRoot, "gbstudio.json"), JSON.stringify({
      rom: "game.gbc", project: { name: gameName, author: "Daniel Prevoznik" },
      colorCorrection: "none",
    }));
    const status = await preview.start(exportRoot, {
      projectRoot: bundle,
      assetsRoot: path.join(root, "dist/web-annotations"),
      deviceAssetsRoot: path.join(root, "assets/devices"),
      deviceAssetsFormat: readChromaticPackageFormat(root),
      romPath: "game.gbc",
      romSha256: digest,
      romSizeBytes: rom.length,
      sourceRevision: digest,
    });
    console.log(status.url);
  } catch (error) {
    await rm(exportRoot, { recursive: true, force: true });
    throw error;
  }

  let closing = false;
  async function close() {
    if (closing) return;
    closing = true;
    try {
      await preview.dispose();
      await hardware.close();
      await rm(exportRoot, { recursive: true, force: true });
    } catch (error) {
      console.error(error.message);
      process.exitCode = 1;
    }
  }
  process.on("SIGINT", close);
  process.on("SIGTERM", close);
}

launch().catch((error) => {
  console.error(`Suno Hero: ${error.message}`);
  process.exitCode = 1;
});
