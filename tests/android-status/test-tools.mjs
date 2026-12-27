import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtemp, readFile, readdir, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { resolveTool, target } from "../../plugins/test-environments/android-tools.mjs";

const lock = "android-device-lock";
const emulator = "android-emulator-profile";
const plugin = fileURLToPath(new URL("../../plugins/test-environments/", import.meta.url));
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const run = promisify(execFile);

async function temp(t) {
  const dir = await mkdtemp(join(tmpdir(), "android tools 名称 "));
  t.after(() => rm(dir, { recursive: true, force: true }));
  return dir;
}

function release(tool, tag, bytes, digest = sha(bytes), endpoint = "latest") {
  const { repo, asset } = target(tool);
  return async url => {
    if (url === `https://api.github.com/repos/${repo}/releases/${endpoint}`) {
      return Response.json({ tag_name: tag, assets: [{ name: asset, digest: "sha256:" + digest }] });
    }
    assert.equal(url, `https://github.com/${repo}/releases/download/${tag}/${asset}`);
    return new Response(bytes);
  };
}

test("asset names match the six upstream matrix targets for both tools", () => {
  for (const tool of [lock, emulator]) {
    for (const os of ["linux", "darwin", "win32"]) {
      for (const arch of ["x64", "arm64"]) {
        const spec = target(tool, os, arch);
        assert.equal(spec.repo, "storytellerF/" + tool);
        assert.equal(spec.artifact, [tool, os, arch].join("-"));
        assert.equal(spec.asset, spec.artifact + (os === "win32" ? ".exe" : ""));
      }
    }
  }
  assert.throws(() => target("../other"));
  assert.throws(() => target(lock, "linux", "ia32"));
});

test("first use installs the stable executable, cache reuse is offline, update can pin a tag", async t => {
  const root = await temp(t);
  const first = await resolveTool(lock, null, { root, get: release(lock, "v1", "first") });
  assert.equal(first.source, "v1");
  if (process.platform !== "win32") assert.equal((await stat(first.path)).mode & 0o777, 0o700);
  const offline = { root, get: assert.fail, gh: assert.fail };
  assert.deepEqual(await resolveTool(lock, null, offline), first);
  const next = await resolveTool(lock, "v2", { root, get: release(lock, "v2", "next", sha("next"), "tags/v2") });
  assert.deepEqual(await resolveTool(lock, null, offline), next);
  assert.equal(await readFile(first.path, "utf8"), "first");
  assert.equal(await readFile(next.path, "utf8"), "next");
  await writeFile(next.path, "corrupt");
  await assert.rejects(resolveTool(lock, null, offline), /SHA-256/);
  const repaired = await resolveTool(lock, "", { root, get: release(lock, "v2", "next") });
  assert.equal(await readFile(repaired.path, "utf8"), "next");
});

test("bad digests, incomplete releases and network errors never replace the active version", async t => {
  const root = await temp(t);
  const installed = await resolveTool(emulator, "", { root, get: release(emulator, "v1", "working") });
  for (const get of [
    release(emulator, "v2", "wrong", sha("expected")),
    async () => Response.json({ tag_name: "v2", assets: [] }),
    async () => new Response(null, { status: 503 }),
    async () => { throw new Error("offline"); },
  ]) {
    await assert.rejects(resolveTool(emulator, "", { root, get, gh: assert.fail }));
    assert.deepEqual(await resolveTool(emulator, null, { root, get: assert.fail }), installed);
  }
  await assert.rejects(resolveTool(emulator, "../v2", { root, get: assert.fail }), /Invalid release tag/);
  const dir = join(root, target(emulator).artifact);
  assert.deepEqual((await readdir(dir)).sort(), [installed.digest, "current.json"].sort());
});

function mainBuild(tool, overrides = {}, sum = sha("main")) {
  const { repo, asset, artifact } = target(tool);
  return async (args, dir) => {
    if (args[0] === "api") {
      assert.equal(args[1], `repos/${repo}/actions/workflows/ci.yml/runs?event=push&branch=main&status=success&per_page=1`);
      return JSON.stringify({ workflow_runs: [{
        id: 101, event: "push", head_branch: "main", conclusion: "success",
        head_repository: { full_name: repo }, head_sha: "a".repeat(40), ...overrides,
      }] });
    }
    assert.deepEqual(args, ["run", "download", "101", "--repo", repo, "--name", artifact, "--dir", dir]);
    await writeFile(join(dir, asset), "main");
    await writeFile(join(dir, asset + ".sha256"), `${sum}  ${asset}\r\n`);
  };
}

test("before the first stable release only a verified successful upstream main push is eligible", async t => {
  const root = await temp(t);
  const gh = mainBuild(lock);
  const get = async () => new Response(null, { status: 404 });
  const first = await resolveTool(lock, null, { root, gh, get });
  assert.equal(first.source, "main@" + "a".repeat(40));
  assert.equal(await readFile(first.path, "utf8"), "main");
  await assert.rejects(resolveTool(lock, "missing", { root, get, gh: assert.fail }), /HTTP 404/);
  for (const override of [{ event: "pull_request" }, { head_branch: "feature" }, { conclusion: "failure" },
    { head_repository: { full_name: "other/fork" } }]) {
    await assert.rejects(resolveTool(lock, "--main", { root, get: assert.fail, gh: mainBuild(lock, override) }), /No successful/);
  }
  await assert.rejects(resolveTool(lock, "--main", { root, get: assert.fail, gh: mainBuild(lock, {}, sha("wrong")) }), /SHA-256/);
  assert.deepEqual(await resolveTool(lock, "--main", { root, get: assert.fail, gh }), first);
});

test("parallel downloads publish a complete version and leave the other tool independent", async t => {
  const root = await temp(t);
  const update = (tool, version) => resolveTool(tool, "", { root, get: release(tool, version, version) });
  const [a, b, other] = await Promise.all([update(lock, "a"), update(lock, "b"), update(emulator, "other")]);
  const current = await resolveTool(lock, null, { root, get: assert.fail });
  assert.ok([a.digest, b.digest].includes(current.digest));
  assert.equal(await readFile(current.path, "utf8"), current.source);
  assert.deepEqual(await resolveTool(emulator, null, { root, get: assert.fail }), other);
});

test("installed shell and MCP entries preserve working directory, paths, argv and exit codes", async t => {
  const cwd = await temp(t);
  const root = join(cwd, "me", "android-tools");
  const env = { ...process.env, XDG_CACHE_HOME: cwd, LOCALAPPDATA: cwd };
  // The current Node executable stands in for either native binary, executing
  // a fixture named after the requested subcommand in the caller's directory.
  const bytes = await readFile(process.execPath);
  const launcher = join(plugin, "android-tools.mjs");
  const bash = process.env.BASH_TEST_BINARY || "bash";
  for (const tool of [lock, emulator]) {
    await resolveTool(tool, "", { root, get: release(tool, "v1", bytes) });
    await writeFile(join(cwd, "serve"), "console.log(JSON.stringify(process.argv.slice(2)))");
    const server = await run(process.execPath, [launcher, tool, "serve"], { cwd, env });
    assert.deepEqual(JSON.parse(server.stdout), ["--panel", join(plugin, tool, "templates", "status-panel.html")]);
    const commands = tool === lock ? ["acquire"] : ["create-avd", "start-avd", "install-sdk", "accept-sdk-licenses"];
    for (const command of commands) {
      await writeFile(join(cwd, command), "console.log(JSON.stringify(process.argv.slice(2)));process.exitCode=23");
      const entry = join(plugin, tool, "scripts", (tool === lock ? "adb-device-lock" : command) + ".sh");
      const args = tool === lock ? ["--lock-path", "/data/local/tmp/test.lock.d", "--test-name", "literal $value"] : ["space 名称.profile"];
      await assert.rejects(run(bash, [entry, ...(tool === lock ? [command] : []), ...args], { cwd, env }), error => {
        assert.equal(error.code, 23, error.stderr);
        assert.deepEqual(JSON.parse(error.stdout), args);
        return true;
      });
    }
  }
});
