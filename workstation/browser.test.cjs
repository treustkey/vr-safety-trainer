const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { mkdtemp, readFile, rm } = require("node:fs/promises");
const { tmpdir } = require("node:os");
const path = require("node:path");
const readline = require("node:readline");
const { test } = require("node:test");
const { chromium } = require("playwright");

test("the workstation preserves the active assignment and reviews the selected import", { timeout: 30000 }, async () => {
    const dir = await mkdtemp(path.join(tmpdir(), "training-browser-"));
    const server = spawn(process.env.PYTHON || "python",
        ["training_app.py", "--port", "0", "--db", path.join(dir, "test.sqlite3")],
        { cwd: path.join(__dirname, ".."), stdio: ["ignore", "pipe", "inherit"] });
    const output = readline.createInterface({ input: server.stdout });
    const closed = once(server, "close");
    let browser;
    try {
        const [url] = await Promise.race([
            once(output, "line"),
            closed.then(([code]) => { throw Error("Training server exited: " + code); })
        ]);
        browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
        const page = await browser.newPage();
        page.setDefaultTimeout(5000);
        await page.goto(url);
        await page.locator('[name=display_name]').fill("Test learner");
        const assign = page.getByRole("button", { name: "Назначить", exact: true });
        await assign.click();
        await page.getByText("Создано назначение №1", { exact: true }).waitFor();
        await page.getByRole("button", { name: "Начать", exact: true }).click();
        await page.getByRole("button", { name: "Панель сигнала", exact: true }).click();
        await assign.click();
        await page.getByText("Создано назначение №2", { exact: true }).waitFor();
        await page.getByRole("button", { name: "Пост связи", exact: true }).click();
        await page.getByRole("button", { name: "Выход из зоны", exact: true }).click();
        await page.getByRole("button", { name: "Завершить и оценить", exact: true }).click();
        await page.getByText(/Оценка сохранена/).waitFor();
        const response = await page.request.get(url + "/api/state");
        assert.ok(response.ok());
        const state = await response.json();
        assert.equal(state.assignments.length, 2);
        assert.equal(state.assignments[0].learner_id, state.assignments[1].learner_id);
        assert.equal(state.assignments[0].scenario_id, state.assignments[1].scenario_id);
        assert.equal(state.attempts.length, 1);
        assert.equal(state.attempts[0].assignment_id, 1);
        assert.equal(await page.locator("#assignment").inputValue(), "1");
        assert.equal(state.events.length, 3);

        const journal = JSON.parse(await readFile(path.join(__dirname, "../data/session_good.json"), "utf8"));
        const sessionId = journal.session_id;
        journal.session_id = "  " + sessionId + "  ";
        await page.locator("#assignment").selectOption("2");
        await page.locator("#file").setInputFiles({
            name: "padded-session.json", mimeType: "application/json",
            buffer: Buffer.from(JSON.stringify(journal))
        });
        await page.getByRole("button", { name: "Импортировать и оценить" }).click();
        await page.waitForFunction(id => document.getElementById("attempt").value === id, sessionId);
        await page.locator("#attempt").selectOption(state.attempts[0].session_id);
        await page.locator("#attempt").selectOption(sessionId);
        await page.locator('[name=feedback]').fill("Imported attempt");
        await page.locator('[name=rationale]').fill("Verified");
        await page.getByRole("button", { name: "Сохранить разбор" }).click();
        await page.locator("#reviews").getByText(/Imported attempt/).waitFor();
        const updated = await (await page.request.get(url + "/api/state")).json();
        assert.equal(updated.attempts.find(a => a.session_id === sessionId).assignment_id, 2);
        assert.equal(updated.reviews.length, 1);
        assert.equal(updated.reviews[0].session_id, sessionId);
    } finally {
        if (browser) await browser.close();
        output.close();
        server.kill();
        await closed.catch(() => {});
        await rm(dir, { recursive: true, force: true });
    }
});
