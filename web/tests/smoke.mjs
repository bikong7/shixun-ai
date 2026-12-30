import { chromium } from "@playwright/test";
import assert from "node:assert/strict";
import { checkWriting } from "./writing.mjs";
import { expect } from "@playwright/test";
const base = process.env.APP_URL || "http://127.0.0.1:18765";
const browser = await chromium.launch({ channel: "msedge", headless: true });
const problems = [];
try {
  for (const width of [1440, 390]) {
    const p = await browser.newPage({ viewport: { width, height: 900 } });
    p.setDefaultTimeout(7500);
    p.on("pageerror", (e) => problems.push(e.message));
    const button = (name) =>
      p.getByRole("button", { name, exact: true }).first();
    async function nav(name) {
      if (width < 970) await p.locator("header .mobile").click();
      await p.locator("nav button").filter({ hasText: name }).first().click();
    }
    await p.goto(base);
    await p.locator(".topic").first().waitFor();
    assert((await p.locator(".topic").count()) > 0);
    async function fit() {
      const [scroll, client] = await p.evaluate(() => [
        document.documentElement.scrollWidth,
        document.documentElement.clientWidth,
      ]);
      assert(scroll <= client + 1, "page width " + scroll + " > " + client);
    }
    await fit();
    if (process.argv.includes("--local-model")) {
      await expect(p.locator(".topic")).toHaveCount(10);
      await expect(p.locator(".rank").last()).toHaveText("10");
      await expect(p.locator(".repo-info")).toContainText("热门项目");
      await expect(p.locator(".side .plan li")).toHaveCount(3);
      await button("收藏").click();
      await p.locator(".topic .saved").waitFor();
      await p.locator(".switch").getByText("已收藏").click();
      await expect(p.locator(".topic")).toHaveCount(1);
      await p.locator(".topic .saved").click();
      await expect(p.locator(".topic")).toHaveCount(0);
      await button("推荐").click();
      await button("忽略").click();
      await expect(p.locator(".topic h3").first()).toContainText("提取文字");
      await button("已忽略").click();
      await button("恢复").click();
      await expect(p.locator(".topic")).toHaveCount(0);
      await button("推荐").click();
      await expect(p.locator(".topic h3").first()).toContainText("免费 VPS");
      await button("配置大模型").click();
      await p.getByLabel("接口地址").waitFor();
      await fit();
      await button("关闭").click();
    }
    await button("开始创作").click();
    await expect(p.locator(".headline")).toHaveValue(/免费 VPS/);
    await p.locator(".headline").fill("验收文章 " + width);
    await p.locator(".bodytext").fill("## 中文正文\n\nWindows 便携版验收。");
    await fit();
    if (width < 970) await button("预览").click();
    await p.locator(".prose h2").waitFor();
    await p.locator("img.cover").waitFor();
    await p.locator(".preview input[type=checkbox]").check();
    await button("保存").click();
    await p.getByText("已保存到文章库", { exact: true }).waitFor();
    const dl = p.waitForEvent("download");
    await button("导出").click();
    assert((await dl).suggestedFilename().endsWith(".html"));
    await button("返回").click();
    await nav("文章库");
    await p.getByText("验收文章 " + width, { exact: true }).waitFor();
    await nav("资源跟踪");
    await button("新增资源").click();
    await p.locator(".dialog input").first().fill("测试资源");
    await p
      .locator(".dialog input")
      .nth(1)
      .fill("https://example.com/resource" + width);
    await button("保存资源").click();
    await p.locator(".record a").first().waitFor();
    await fit();
    await nav("运营数据");
    await p.locator("textarea").fill("1,102,23,4,5");
    await button("导入数据").click();
    await p.getByText("102", { exact: true }).waitFor();
    await nav("工作台设置");
    await fit();
    for (const platform of ["微信公众号", "小红书", "抖音"]) {
      await expect(
        p.getByRole("checkbox", { name: new RegExp(platform) }),
      ).toBeChecked();
    }
    await p.locator("summary").filter({ hasText: "订阅设置" }).click();
    await expect(p.getByPlaceholder("留空使用公开索引")).toHaveCount(3);
    await fit();
    if (process.argv.includes("--local-model")) {
      await button("配置大模型").click();
      await p.getByLabel("接口地址").waitFor();
      await button("关闭").click();
    }
    await button("保存全部设置").click();
    await p.getByText("设置已保存", { exact: true }).waitFor();
    await nav("采集记录");
    await fit();
    await p.close();
    console.log(width, "ok");
  }
  if (process.argv.includes("--local-model")) {
    await checkWriting(browser, base, problems);
  }
  assert.deepEqual(problems, []);
} finally {
  await browser.close();
}
