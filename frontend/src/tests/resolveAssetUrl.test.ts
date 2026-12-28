import { describe, expect, it } from "vitest";
import { resolveAssetUrl } from "../api/client";

describe("resolveAssetUrl", () => {
  it("keeps absolute http(s) URLs untouched", () => {
    expect(resolveAssetUrl("https://example.com/img.png")).toBe("https://example.com/img.png");
    expect(resolveAssetUrl("http://example.com/img.png")).toBe("http://example.com/img.png");
  });

  it("rewrites backend asset paths onto the API origin", () => {
    const resolved = resolveAssetUrl("/uploads/media/abc.jpg");
    expect(resolved).toMatch(/^https?:\/\/[^/]+\/uploads\/media\/abc\.jpg$/);
  });

  it("keeps other site-relative paths for the frontend origin", () => {
    expect(resolveAssetUrl("/images/photo.jpg")).toBe("/images/photo.jpg");
    expect(resolveAssetUrl("/api/subjects")).toMatch(/^https?:\/\/[^/]+\/api\/subjects$/);
  });

  it("allows only raster image data URLs", () => {
    expect(resolveAssetUrl("data:image/png;base64,aGk=")).toBe("data:image/png;base64,aGk=");
    expect(resolveAssetUrl("data:image/jpeg;base64,aGk=")).toBe("data:image/jpeg;base64,aGk=");
  });

  it("neutralizes executable and SVG data URLs", () => {
    // Active-content data URLs must never reach an href/src.
    expect(resolveAssetUrl("data:text/html,<script>alert(1)</script>")).toBe("");
    expect(resolveAssetUrl("data:image/svg+xml,<svg onload='alert(1)'/>")).toBe("");
    expect(resolveAssetUrl("data:application/pdf,%PDF")).toBe("");
  });

  it("neutralizes dangerous and non-http schemes", () => {
    expect(resolveAssetUrl("javascript:alert(1)")).toBe("");
    expect(resolveAssetUrl("vbscript:msgbox")).toBe("");
    expect(resolveAssetUrl("file:///etc/passwd")).toBe("");
    expect(resolveAssetUrl("ftp://example.com/file")).toBe("");
  });

  it("neutralizes protocol-relative and scheme-relative URLs", () => {
    expect(resolveAssetUrl("//evil.example/pixel.png")).toBe("");
  });

  it("neutralizes bare and malformed values", () => {
    expect(resolveAssetUrl("")).toBe("");
    expect(resolveAssetUrl(null)).toBe("");
    expect(resolveAssetUrl(undefined)).toBe("");
    expect(resolveAssetUrl("not-a-url")).toBe("");
  });
});
