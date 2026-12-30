import assert from "node:assert/strict";
import { expect } from "@playwright/test";

// Only run against the temporary app and model started by tests/browser.py.
export async function checkWriting(browser, base, problems) {
  assert.equal(new URL(base).hostname, "127.0.0.1");
  async function openPage() {
    const p = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    p.setDefaultTimeout(7500);
    p.on("pageerror", (e) => problems.push(e.message));
    await p.goto(base);
    await p.locator(".topic").first().waitFor();
    return p;
  }
  const p = await openPage();
  const button = (name) => p.getByRole("button", { name, exact: true }).first();
  const body = p.locator(".bodytext");
  const model = p.locator("fieldset select").filter({ hasText: "本地提纲" });
  const review = p.locator(".preview input[type=checkbox]");
  const confirm = () => p.once("dialog", (dialog) => dialog.accept());
  await button("开始创作").click();
  await expect(p.locator("fieldset .plan li")).toHaveCount(3);
  await p.getByLabel("我的观点与实测记录").fill("草稿编辑中");
  await button("配置大模型").click();
  const dialog = p.getByRole("dialog");
  const provider = process.env.TEST_PROVIDER;
  assert.equal(new URL(provider).hostname, "127.0.0.1");
  await dialog.getByLabel("接口地址").fill(provider + "/missing");
  await button("获取模型列表").click();
  await expect(dialog.getByRole("alert")).toContainText("手动");
  await dialog.getByLabel("手动填写模型 ID").fill("manual");
  await expect(button("加密保存并启用")).toBeEnabled();
  await dialog.getByLabel("接口地址").fill(provider + "/chat/completions/");
  await button("获取模型列表").click();
  await expect(dialog.locator("option")).toHaveCount(2);
  await dialog.getByLabel("默认写作模型").selectOption("local-test");
  await button("加密保存并启用").click();
  await expect(dialog).toHaveCount(0);
  await expect(p.getByLabel("我的观点与实测记录")).toHaveValue("草稿编辑中");
  console.log("model discovery, manual fallback and in-place activation OK");
  await expect(model).toHaveValue("local-test");
  await model.selectOption("");
  await button("生成提纲").click();
  await expect(body).toHaveValue(/【待补充】/);
  await expect(body).toHaveValue(/如何停用/);
  confirm();
  await button("返回").click();

  await button("开始创作").click();
  await p.getByLabel("我的观点与实测记录").fill("仅使用示例资料");
  await button("起草").click();
  await expect(body).toHaveValue(/## 初稿/);
  await expect(p.locator(".headline")).toHaveValue("隔离测试稿");
  await expect(p.locator(".prose")).toContainText("本文使用 AI 辅助创作");
  await review.check();
  confirm();
  await button("润色").click();
  await expect(body).toHaveValue(/## 润色稿/);
  await expect(review).not.toBeChecked();
  await expect(p.getByPlaceholder("摘要，最多 120 字")).toHaveValue(
    "润色稿摘要",
  );
  const edited = (await body.inputValue()) + "\n\n作者手动修改";
  await body.fill(edited);
  confirm();
  await button("润色").click();
  await expect(p.getByRole("status")).toContainText("已保留原文");
  await expect(body).toHaveValue(edited);
  await expect(p.locator(".editorbar")).toContainText("已保存 · v2");
  console.log("outline, draft, polish, review reset and invalid output OK");

  const other = await openPage();
  await other.locator("nav button").filter({ hasText: "文章库" }).click();
  const record = other.locator(".record").filter({ hasText: "隔离测试稿" });
  await record.getByRole("button", { name: "编辑" }).click();
  await expect(other.locator(".bodytext")).toHaveValue(edited);
  await other.locator(".bodytext").fill("另一个窗口的修改");

  confirm();
  await p.locator(".editorbar select").selectOption("1");
  await expect(body).toHaveValue(/## 初稿/);
  await expect(review).not.toBeChecked();
  await button("保存").click();
  await expect(p.locator(".editorbar")).toContainText("已保存 · v3");
  await other.getByRole("button", { name: "保存", exact: true }).click();
  await expect(other.getByRole("status")).toContainText("另一窗口已更新此稿");
  await expect(other.locator(".bodytext")).toHaveValue("另一个窗口的修改");
  await p.reload();
  await p.locator("nav button").filter({ hasText: "文章库" }).click();
  const saved = p.locator(".record").filter({ hasText: "隔离测试稿" });
  await expect(saved).toContainText("v3");
  await saved.getByRole("button", { name: "编辑" }).click();
  await expect(body).toHaveValue(/## 初稿/);
  console.log("version restore, second editor conflict and reload OK");
  await other.close();
  await p.close();
}
