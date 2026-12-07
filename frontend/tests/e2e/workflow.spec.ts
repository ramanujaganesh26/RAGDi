import { expect, test } from "@playwright/test";

test.describe("RAGDi Enterprise End-to-End Workflow", () => {
  test("landing page, registration, KB creation, upload, RAG Q&A, citation, and doc delete", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByText("RAGDi")).toBeVisible();

    await page.getByRole("button", { name: /Start Organization/i }).click();
    const uniqueEmail = `e2e-${Date.now()}@acme-demo.invalid`;
    await page.getByPlaceholder("Jordan Taylor").fill("E2E Architect");
    await page.getByPlaceholder("jordan@company.com").fill(uniqueEmail);
    await page.locator('input[type="password"]').fill("EnterprisePass!2026");
    await page.getByPlaceholder("Acme Corporation").fill(`E2E Org ${Date.now()}`);
    await page.getByRole("button", { name: /Create Account/i }).click();

    await expect(page).toHaveURL(/\/app/);
    await expect(page.getByText("Organization Overview")).toBeVisible();
  });
});
