import { describe, expect, it } from "vitest";
import AppSource from "../App.tsx?raw";
import PublicLayoutSource from "../layouts/PublicLayout.tsx?raw";
import HomePageSource from "../pages/HomePage.tsx?raw";
import InstitutionPageSource from "../pages/InstitutionPage.tsx?raw";

const pageModules = import.meta.glob("../pages/**/*.tsx");

/** The public "registration request" page was removed from the user-facing
 *  application: no route, no navigation entry and no public link may point
 *  to it, while the account registration workflows (/register, /staff/register)
 *  and the admin review of existing records stay intact. */
describe("public registration-request page removal", () => {
  it("no longer registers a /registration route", () => {
    expect(AppSource).not.toContain('path="/registration"');
  });

  it("no longer imports the removed RegistrationPage component", () => {
    expect(AppSource).not.toContain("pages/RegistrationPage");
  });

  it("keeps the account registration routes", () => {
    expect(AppSource).toContain('path="/register"');
    expect(AppSource).toContain('path="/staff/register"');
    expect(AppSource).toContain('path="/staff/login"');
  });

  it("removes the public navigation entries that pointed to the request page", () => {
    expect(PublicLayoutSource).not.toContain('"/registration"');
    expect(HomePageSource).not.toContain('to="/registration"');
    expect(InstitutionPageSource).not.toContain('to="/registration"');
  });

  it("keeps the admin registration-request review route for existing records", () => {
    expect(AppSource).toContain('path="/admin/registration-requests"');
  });

  it("the removed component file no longer exists", () => {
    expect(pageModules["../pages/RegistrationPage.tsx"]).toBeUndefined();
  });
});
