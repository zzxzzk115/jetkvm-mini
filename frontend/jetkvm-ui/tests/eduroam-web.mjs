import assert from "node:assert/strict";
import { mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync, gunzipSync } from "node:zlib";

import { chromium } from "@playwright/test";
import tailwindcss from "@tailwindcss/vite";
import { createServer } from "vite";

const root = fileURLToPath(new URL("../", import.meta.url));
const fixtures = resolve(root, "../../tools/eduroam/profiles");
const out = resolve(root, "../../artifacts/eduroam-update-preview");
await mkdir(out, { recursive: true });
const raw = await readFile(resolve(root, "src/eduroam/catalog.json"));
const catalog = JSON.parse(raw);
const compressed = gzipSync(raw);
const testUpdate = process.env.EDUROAM_TEST_UPDATE
  ? await readFile(process.env.EDUROAM_TEST_UPDATE)
  : Buffer.concat([
      Buffer.from("JKC5"),
      Buffer.alloc(140),
      gzipSync(JSON.stringify({ ...catalog, revision: 1, certs: catalog.certs.map((_, i) => i) })),
    ]);
const expectedVersion = JSON.parse(gunzipSync(testUpdate.subarray(144)));
const feed = "https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/eduroam-feed/latest.jkc";
let downloads = 0;
let applied = false;
let unavailable = false;
let loads = 0;
const server = await createServer({
  root,
  configFile: false,
  plugins: [
    tailwindcss(),
    {
      name: "eduroam-test",
      configureServer(vite) {
        vite.middlewares.use("/static/eduroam-current.json", (_req, res) => {
          if (!applied) {
            res.statusCode = 204;
            return res.end();
          }
          res.setHeader("Content-Type", "application/json");
          res.setHeader("Content-Encoding", "gzip");
          res.end(testUpdate.subarray(144));
        });
        vite.middlewares.use("/device/eduroam-catalog", async (req, res) => {
          const chunks = [];
          for await (const chunk of req) chunks.push(chunk);
          if (req.method !== "POST" || !Buffer.concat(chunks).equals(testUpdate)) {
            res.statusCode = 400;
            return res.end("signature");
          }
          const old = applied;
          applied = true;
          res.end(old ? "current" : "updated");
        });
        vite.middlewares.use("/static/eduroam.json", (_req, res) => {
          loads++;
          if (unavailable) {
            res.statusCode = 500;
            return res.end();
          }
          res.setHeader("Content-Type", "application/json");
          res.setHeader("Content-Encoding", "gzip");
          res.end(compressed);
        });
        vite.middlewares.use("/edu-test", (_req, res) => {
          res.setHeader("Content-Type", "text/html");
          res.end(
            '<!doctype html><meta charset="utf-8"><div id="root" style="padding:32px;max-width:760px;margin:auto"></div><script type="module" src="/tests/eduroam-mock.jsx"></script>',
          );
        });
      },
    },
  ],
  resolve: { tsconfigPaths: true },
  server: { host: "127.0.0.1", port: 5193, hmr: false, open: false },
  logLevel: "error",
});
let browser;
try {
  await server.listen();
  browser = await chromium.launch({
    executablePath: process.env.EDGE_BIN || process.env.CHROME_BIN,
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width: 960, height: 808 } });
  page.setDefaultTimeout(20000);
  const url = server.resolvedUrls.local[0];
  const errors = [],
    external = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", msg => {
    if (
      msg.type() === "error" &&
      !msg.location().url.endsWith("/device/eduroam-catalog") &&
      !(unavailable && msg.location().url.endsWith("/static/eduroam.json"))
    )
      errors.push(msg.text().slice(0, 160));
  });
  await page.route("**/*", route => {
    const target = route.request().url();
    if (target === feed) {
      downloads++;
      assert.equal(route.request().method(), "GET");
      assert.equal(route.request().headers().referer, undefined);
      assert.equal(route.request().headers().cookie, undefined);
      return route.fulfill({
        status: 200,
        headers: { "Access-Control-Allow-Origin": "*" },
        body: testUpdate,
      });
    }
    if (!target.startsWith(url)) {
      external.push(target.split("?")[0]);
      return route.abort();
    }
    return route.continue();
  });
  await page.context().addCookies([{ url, name: "JETKVM_LOCALE", value: "zh" }]);
  await page.goto(url + "edu-test");
  const coverage = await page.evaluate(async () => {
    const { loadCatalog, makeRequest, defaultProfile } = await import("/src/eduroam/profile.ts");
    const db = await loadCatalog();
    const { profiles, schools } = db.data;
    let hosts = 0,
      tested = 0;
    const check = p => {
      for (const name of p.servers) {
        const server = name.replace(/^\*\./, "auth.");
        const req = makeRequest(p, server, "demo@" + p.realm, "test", false);
        if (!req.ca.startsWith("-----BEGIN CERTIFICATE-----") || req.remember)
          throw Error("Invalid preset");
        hosts++;
      }
      tested++;
    };
    for (const realm of new Set(profiles.map(row => row[3]).filter(Boolean))) {
      const list = db.match(realm);
      if (!list.length || (new Set(list.map(row => row.id)).size > 1 && defaultProfile(list)))
        throw Error("Realm mismatch");
      for (const p of list) check(p);
    }
    for (const sid of new Set(profiles.filter(row => !row[3]).map(row => row[0]))) {
      const name = schools.find(s => s[0] === sid)[2];
      const result = db.findSchools(name).find(s => s.id === sid);
      if (!result) throw Error("Unsearchable school " + sid);
      for (const p of result.manual) check({ ...p, realm: "manual.example" });
    }
    if (tested !== profiles.length) throw Error("Incomplete coverage");
    if (!db.match("leeds.ac.uk", 4102444800).every(p => p.expired))
      throw Error("Expired CA accepted");
    return hosts;
  });
  console.log(
    catalog.profiles.length,
    "presets,",
    coverage,
    "authentication server choices checked",
  );
  const dialog = page.getByTestId("eduroam-form");
  const account = page.locator("#eduroam-account");
  const password = page.locator("#eduroam-password");
  const submit = dialog.locator("button[type=submit]");
  await page.getByRole("button", { name: "设置", exact: true }).click();
  await account.fill("student@leeds.ac.uk");
  await dialog.getByText("University of Leeds", { exact: true }).waitFor();
  assert.equal(await password.isEnabled(), true);
  await page.screenshot({ path: resolve(out, "leeds.png") });
  assert.equal(downloads, 0);
  const updateButton = dialog.getByRole("button", { name: "一键更新预设库" });
  await password.fill("never-to-github");
  await updateButton.click();
  await dialog.getByText(/更新完成/).waitFor();
  await dialog
    .getByText("预设库 · " + expectedVersion.seq + "." + expectedVersion.revision)
    .waitFor();
  assert.equal(await password.inputValue(), "");
  assert.equal(downloads, 1);
  await page.screenshot({ path: resolve(out, "updated.png") });
  await updateButton.click();
  await dialog.getByText("已是最新版本。").waitFor();
  const upload = dialog.locator('input[accept=".jkc"]');
  const broken = Buffer.from(testUpdate);
  broken[145] ^= 1;
  await upload.setInputFiles({
    name: "bad.jkc",
    mimeType: "application/octet-stream",
    buffer: broken,
  });
  await dialog.getByText(/签名无效/).waitFor();
  await page.screenshot({ path: resolve(out, "rejected.png") });
  await upload.setInputFiles({
    name: "latest.jkc",
    mimeType: "application/octet-stream",
    buffer: testUpdate,
  });
  await dialog.getByText("已是最新版本。").waitFor();
  assert.equal(downloads, 2);
  await account.fill("student@LEEDS.AC.UK");
  assert.equal(await password.isEnabled(), true);
  await account.fill("example@mail.leeds.ac.uk");
  assert.equal(await password.isEnabled(), false);
  const search = dialog.locator("details input:not([type=file])");
  await search.fill("Oxford");
  await dialog.getByText("University of Oxford · UK", { exact: true }).waitFor();
  await page.screenshot({ path: resolve(out, "directory.png") });
  await search.fill("");
  await account.fill("staff@manchester.ac.uk");
  assert.equal(await password.isEnabled(), false);
  await dialog
    .getByLabel("认证服务器", { exact: true })
    .selectOption("radius.its.manchester.ac.uk");
  assert.equal(await password.isEnabled(), true);
  await dialog
    .locator("details input[type=file]")
    .setInputFiles(resolve(fixtures, "leeds.eap-config"));
  await dialog.getByText("移除导入的配置").waitFor();
  assert.equal(await password.isEnabled(), false);
  await account.fill("student@leeds.ac.uk");
  assert.equal(await password.isEnabled(), true);
  await dialog.getByText("移除导入的配置").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: resolve(out, "mobile.png") });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await password.fill("mock-value");
  await submit.click();
  await dialog.waitFor({ state: "detached" });
  const calls = await page.evaluate(() => window.testRequests);
  assert.equal(calls.length, 1);
  const r = calls[0];
  assert.equal(r.method, "saveEduroam");
  assert.equal(r.params.server, "radius.leeds.ac.uk");
  assert.equal(r.params.username, "student@leeds.ac.uk");
  assert.equal(r.params.password, "mock-value");
  assert.equal(r.params.remember, false);
  assert.equal(r.params.method, 1);
  assert.equal(
    r.params.ca,
    (await readFile(resolve(fixtures, "leeds-ca.pem"), "utf8")).replaceAll("\r\n", "\n"),
  );
  assert.equal(loads, 1);
  await page.setViewportSize({ width: 960, height: 900 });
  await page.getByRole("button", { name: "设置", exact: true }).click();
  const wildcard = catalog.profiles.find(row => row[3] && row[5][0].startsWith("*.") && !row[8]);
  assert.ok(wildcard);
  await account.fill("demo@" + wildcard[3]);
  const chooser = dialog.getByLabel("配置", { exact: true });
  if (await chooser.isVisible())
    await chooser.selectOption(
      String(catalog.profiles.filter(row => row[3] === wildcard[3]).indexOf(wildcard)),
    );
  const serverInput = page.locator("#eduroam-server");
  await serverInput.fill(wildcard[5][0]);
  assert.equal(await password.isEnabled(), false);
  await page.screenshot({ path: resolve(out, "server.png") });
  await serverInput.fill("unrelated.example");
  assert.equal(await password.isEnabled(), false);
  await serverInput.fill(wildcard[5][0].replace("*.", "radius."));
  assert.equal(await password.isEnabled(), true);
  await account.fill("demo@unlisted.example");
  const noRealm = catalog.profiles.find(
    row => !row[3] && row[5].length === 1 && !row[5][0].includes("*") && !row[9],
  );
  await search.fill(catalog.schools.find(row => row[0] === noRealm[0])[2]);
  await page.screenshot({ path: resolve(out, "manual.png") });
  await dialog.getByRole("button", { name: /选用/ }).first().click();
  assert.equal(await password.isEnabled(), true);
  await account.fill("demo@another.example");
  assert.equal(await password.isEnabled(), false);
  const needsCA = catalog.profiles.find(row => row[3] && row[9]);
  assert.ok(needsCA);
  await account.fill("demo@" + needsCA[3]);
  assert.equal(await password.isEnabled(), false);
  await chooser.selectOption(
    String(catalog.profiles.filter(row => row[3] === needsCA[3]).indexOf(needsCA)),
  );
  await dialog.getByText("CA · " + needsCA[9], { exact: true }).waitFor();
  await page.screenshot({ path: resolve(out, "ca.png") });
  unavailable = true;
  await page.reload();
  await page.getByRole("button", { name: "设置", exact: true }).click();
  await dialog.getByText(/预设库缺失/).waitFor();
  await page.screenshot({ path: resolve(out, "catalog-error.png") });
  await account.fill("demo@leeds.ac.uk");
  assert.equal(await password.isEnabled(), false);
  await dialog
    .locator("details input[type=file]")
    .setInputFiles(resolve(fixtures, "leeds.eap-config"));
  await dialog.getByText("移除导入的配置").waitFor();
  assert.equal(await password.isEnabled(), true);
  assert.deepEqual(external, []);
  assert.deepEqual(errors, []);
  console.log(
    "Web UI: preset, suffix isolation, search, multiple servers, CAT import, mobile and RPC passed.",
  );
} finally {
  await browser?.close();
  await server.close();
}
