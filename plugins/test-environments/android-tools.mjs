// Resolve only the two upstream CLIs. Keep downloads outside the project and
// installed plugin, so read-only installations and concurrent sessions work.
import { execFile, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { chmod, lstat, mkdir, mkdtemp, readFile, rename, rm, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { isAbsolute, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const tools = ["android-device-lock", "android-emulator-profile"];
const sha256 = bytes => createHash("sha256").update(bytes).digest("hex");
const digestPattern = /^[a-f0-9]{64}$/;
const tagPattern = /^[a-zA-Z0-9][a-zA-Z0-9._+-]*$/;

export function target(tool, os = process.platform, arch = process.arch) {
  if (!tools.includes(tool)) throw new Error("Expected " + tools.join(" or "));
  if (!["linux", "darwin", "win32"].includes(os) || !["x64", "arm64"].includes(arch)) {
    throw new Error(`Unsupported Android tool platform: ${os}-${arch}`);
  }
  const artifact = `${tool}-${os}-${arch}`;
  return { tool, repo: `storytellerF/${tool}`, artifact, asset: artifact + (os === "win32" ? ".exe" : "") };
}

function cacheHome() {
  const base = process.platform === "win32" ? process.env.LOCALAPPDATA : process.env.XDG_CACHE_HOME;
  return join(base && isAbsolute(base) ? base : join(homedir(), ".cache"), "me", "android-tools");
}

async function request(url) {
  return fetch(url, { headers: { "User-Agent": "me-android-tools" }, signal: AbortSignal.timeout(60_000) });
}

async function github(args, cwd) {
  try {
    const { stdout } = await promisify(execFile)("gh", args, {
      cwd, timeout: 120_000, windowsHide: true,
      env: { ...process.env, GH_HOST: "github.com", GH_PROMPT_DISABLED: "1" },
    });
    return stdout;
  } catch (error) {
    throw new Error(`Cannot download main artifact. Check gh auth status and the upstream main workflow (${error.code}).`);
  }
}

async function mainArtifact({ repo, artifact, asset }, stage, gh) {
  const api = `repos/${repo}/actions/workflows/ci.yml/runs?event=push&branch=main&status=success&per_page=1`;
  const result = JSON.parse(await gh(["api", api], stage));
  const run = result.workflow_runs?.[0];
  if (!Number.isSafeInteger(run?.id) || run.event !== "push" || run.head_branch !== "main" ||
      run.conclusion !== "success" || run.head_repository?.full_name !== repo || !/^[a-f0-9]{40}$/.test(run.head_sha)) {
    throw new Error(`No successful main push build for ${repo}`);
  }
  await gh(["run", "download", String(run.id), "--repo", repo, "--name", artifact, "--dir", stage], stage);
  const file = join(stage, asset);
  if (!(await lstat(file)).isFile() || !(await lstat(file + ".sha256")).isFile()) {
    throw new Error("Expected regular artifact files");
  }
  const checksum = (await readFile(file + ".sha256", "utf8")).trim();
  const digest = checksum.slice(0, 64);
  if (checksum !== `${digest}  ${asset}`) throw new Error("Unexpected checksum filename");
  return { source: `main@${run.head_sha}`, digest, bytes: await readFile(file) };
}

async function download(spec, selector, stage, { get, gh }) {
  if (selector === "--main") return mainArtifact(spec, stage, gh);
  const { repo, asset } = spec;
  const endpoint = selector ? "tags/" + encodeURIComponent(selector) : "latest";
  const response = await get(`https://api.github.com/repos/${repo}/releases/${endpoint}`);
  // A fresh repository may have a successful main build but no stable release.
  if (!selector && response.status === 404) return mainArtifact(spec, stage, gh);
  if (!response.ok) throw new Error(`Cannot read ${repo} release (HTTP ${response.status})`);
  const release = await response.json();
  const tag = release.tag_name;
  if (typeof tag !== "string" || !tagPattern.test(tag) || release.draft ||
      (selector ? tag !== selector : release.prerelease)) {
    throw new Error("Unexpected upstream release");
  }
  const entry = release.assets.find(item => item.name === asset);
  if (!entry || !/^sha256:[a-f0-9]{64}$/.test(entry.digest)) {
    throw new Error(`Missing executable or GitHub SHA-256 digest for ${asset} in ${tag}`);
  }
  const binary = await get(`https://github.com/${repo}/releases/download/${encodeURIComponent(tag)}/${asset}`);
  if (!binary.ok) throw new Error(`Cannot download ${asset} (HTTP ${binary.status})`);
  return { source: tag, digest: entry.digest.slice(7), bytes: Buffer.from(await binary.arrayBuffer()) };
}

async function cached(dir, spec) {
  let marker;
  try {
    marker = await readFile(join(dir, "current.json"), "utf8");
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
  const { digest, source } = JSON.parse(marker);
  if (typeof digest !== "string" || !digestPattern.test(digest)) throw new Error("Invalid cached digest. Run update.");
  const path = join(dir, digest, spec.asset);
  if (!(await lstat(path)).isFile() || sha256(await readFile(path)) !== digest) {
    throw new Error("Cached executable failed SHA-256 verification. Run update.");
  }
  return { path, digest, source };
}

export async function resolveTool(tool, update = null, { root = cacheHome(), get = request, gh = github } = {}) {
  const spec = target(tool);
  const dir = join(root, spec.artifact);
  if (update === null) {
    const installed = await cached(dir, spec);
    if (installed) return installed;
  } else if (update !== "" && update !== "--main" && !tagPattern.test(update)) {
    throw new Error("Invalid release tag");
  }
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const stage = await mkdtemp(join(dir, ".download-"));
  try {
    const { source, digest, bytes } = await download(spec, update, stage, { get, gh });
    if (!bytes.length || !digestPattern.test(digest) || digest !== sha256(bytes)) {
      throw new Error(`SHA-256 verification failed for ${spec.asset}`);
    }
    // Publish the verified executable before switching the pointer. An older
    // version can stay open on Windows while a new executable is installed.
    const version = join(dir, digest);
    const path = join(version, spec.asset);
    await mkdir(version, { recursive: true, mode: 0o700 });
    const temp = join(stage, "verified");
    await writeFile(temp, bytes, { flag: "wx", mode: 0o700 });
    await chmod(temp, 0o700);
    try {
      await rename(temp, path);
    } catch (error) {
      // Windows refuses replacement if the same build is currently running.
      if (!["EACCES", "EPERM", "EEXIST"].includes(error.code) ||
          !(await lstat(path)).isFile() || sha256(await readFile(path)) !== digest) throw error;
    }
    const marker = join(stage, "current.json");
    await writeFile(marker, JSON.stringify({ source, digest }) + "\n", { flag: "wx" });
    await rename(marker, join(dir, "current.json"));
    return { path, source, digest };
  } finally {
    await rm(stage, { recursive: true, force: true });
  }
}

async function launch(path, args) {
  const child = spawn(path, args, { stdio: "inherit", windowsHide: false });
  // The Windows console already delivers Ctrl+C/Break to the native owner.
  // child.kill() on Windows would terminate it without running cleanup.
  const signals = process.platform === "win32" ? ["SIGINT", "SIGBREAK"] : ["SIGINT", "SIGTERM"];
  const handlers = signals.map(signal => {
    const forward = () => { if (process.platform !== "win32") child.kill(signal); };
    process.on(signal, forward);
    return () => process.off(signal, forward);
  });
  try {
    const [code, signal] = await once(child, "exit");
    process.exitCode = code ?? (signal === "SIGINT" ? 130 : 143);
  } finally {
    for (const remove of handlers) remove();
  }
}

async function main([tool, command, ...args]) {
  if (command === "update") {
    let selector;
    if (!args.length) selector = "";
    else if (args.length === 1 && args[0] === "--main") selector = "--main";
    else if (args.length === 2 && args[0] === "--tag" && tagPattern.test(args[1])) selector = args[1];
    else throw new Error("Usage: update [--main | --tag TAG]");
    const { source, digest } = await resolveTool(tool, selector);
    console.log(`${tool} ${source} sha256:${digest}`);
    return;
  }
  const { path } = await resolveTool(tool);
  if (command === "path") {
    console.log(process.platform === "win32" ? path.replaceAll("\\", "/") : path);
    return;
  }
  if (command === "serve") {
    const panel = fileURLToPath(new URL(`./${tool}/templates/status-panel.html`, import.meta.url));
    await launch(path, ["serve", "--panel", panel]);
  } else {
    await launch(path, [command ?? "--help", ...args]);
  }
}

if (import.meta.main === undefined) {
  throw new Error("Android tools require Node.js 22.18 or newer.");
}

if (import.meta.main) {
  main(process.argv.slice(2)).catch(error => {
    console.error(`Android tools: ${error.message}`);
    process.exitCode = 1;
  });
}
