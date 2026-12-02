import { expect, test } from "@playwright/test"
import type { Role } from "../src/client"
import { createUserWithRole, updateUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

const signedOut = { cookies: [], origins: [] }

async function createAndLogIn(
  page: Parameters<typeof logInUser>[0],
  role: Role,
) {
  const email = randomEmail()
  const password = randomPassword()
  const user = await createUserWithRole({ email, password, role })
  await logInUser(page, email, password)
  return { id: user.id, email }
}

const sidebarLink = (page: Parameters<typeof logInUser>[0], name: string) =>
  page.getByRole("link", { name, exact: true })

test.describe("Member", () => {
  test.use({ storageState: signedOut })

  test("sees no Admin/Metrics menu and is redirected from those pages", async ({
    page,
  }) => {
    await createAndLogIn(page, "member")

    await expect(sidebarLink(page, "Items")).toBeVisible()
    await expect(sidebarLink(page, "Admin")).toHaveCount(0)
    await expect(sidebarLink(page, "Metrics")).toHaveCount(0)

    for (const path of ["/admin", "/metrics"]) {
      await page.goto(path)
      await expect(page).toHaveURL("/")
      await expect(
        page.getByText("You don't have access to that page"),
      ).toBeVisible()
    }
  })

  test("can delete their own account (Danger zone tab is shown)", async ({
    page,
  }) => {
    await createAndLogIn(page, "member")
    await page.goto("/settings")
    await expect(page.getByRole("tab", { name: "Danger zone" })).toBeVisible()
  })
})

test.describe("Manager", () => {
  test.use({ storageState: signedOut })

  test("sees Admin and Metrics, but the users table is read-only", async ({
    page,
  }) => {
    await createAndLogIn(page, "manager")
    const other = await createUserWithRole({
      email: randomEmail(),
      password: randomPassword(),
      role: "member",
    })

    await expect(sidebarLink(page, "Admin")).toBeVisible()
    await expect(sidebarLink(page, "Metrics")).toBeVisible()

    await page.goto("/admin")
    await expect(page.getByRole("heading", { name: "Users" })).toBeVisible()
    const row = page.getByRole("row").filter({ hasText: other.email })
    await expect(row).toBeVisible()
    await expect(row.getByText("Member")).toBeVisible()
    await expect(page.getByRole("button", { name: "Add User" })).toHaveCount(0)
    await expect(row.getByRole("button")).toHaveCount(0)
  })

  test("can view the metrics page", async ({ page }) => {
    await createAndLogIn(page, "manager")
    await page.goto("/metrics")
    await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible()
    await expect(page.getByText("Total users:")).toBeVisible()
    await expect(page.getByText("Manager:")).toBeVisible()
  })
})

test.describe("Admin", () => {
  test("sees Admin and Metrics in the menu", async ({ page }) => {
    await page.goto("/")
    await expect(sidebarLink(page, "Admin")).toBeVisible()
    await expect(sidebarLink(page, "Metrics")).toBeVisible()
  })

  test("creates a manager through the form", async ({ page }) => {
    await page.goto("/admin")
    const email = randomEmail()
    const password = randomPassword()

    await page.getByRole("button", { name: "Add User" }).click()
    await page.getByPlaceholder("Email").fill(email)
    await page.getByPlaceholder("Password").first().fill(password)
    await page.getByPlaceholder("Password").last().fill(password)
    await page.getByRole("dialog").getByRole("combobox").click()
    await page.getByRole("option", { name: "Manager" }).click()
    await page.getByLabel("Is active?").check()
    await page.getByRole("button", { name: "Save" }).click()

    await expect(page.getByText("User created successfully")).toBeVisible()
    const row = page.getByRole("row").filter({ hasText: email })
    await expect(row.getByText("Manager")).toBeVisible()
  })

  test("changes a user's role from the edit form", async ({ page }) => {
    const email = randomEmail()
    await createUserWithRole({
      email,
      password: randomPassword(),
      role: "member",
    })
    await page.goto("/admin")

    const row = page.getByRole("row").filter({ hasText: email })
    await row.getByRole("button").click()
    await page.getByRole("menuitem", { name: "Edit User" }).click()
    await page.getByRole("dialog").getByRole("combobox").click()
    await page.getByRole("option", { name: "Manager" }).click()
    await page.getByRole("button", { name: "Save" }).click()

    await expect(page.getByText("User updated successfully")).toBeVisible()
    await expect(row.getByText("Manager")).toBeVisible()
  })

  test("can view the metrics page", async ({ page }) => {
    await page.goto("/metrics")
    await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible()
    await expect(page.getByText("Admin:")).toBeVisible()
  })
})

test.describe("Existing sessions follow role changes immediately", () => {
  test.use({ storageState: signedOut })

  test("promotion, demotion and deactivation apply without re-login", async ({
    page,
  }) => {
    const { id } = await createAndLogIn(page, "member")

    await page.goto("/admin")
    await expect(page).toHaveURL("/") // member: no access

    await updateUser(id, { role: "manager" })
    await page.goto("/admin")
    await expect(page.getByRole("heading", { name: "Users" })).toBeVisible()

    await updateUser(id, { role: "member" })
    await page.goto("/admin")
    await expect(page).toHaveURL("/")

    await updateUser(id, { is_active: false })
    await page.goto("/items")
    await expect(page).toHaveURL(/\/login/) // 401 ends the session
  })
})
