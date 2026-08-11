import { describe, expect, it } from "vitest";

import { scriptToMarkdown } from "@/lib/script";
import type { ScriptOutput } from "@/lib/types";

const script: ScriptOutput = {
  title: "Why the sky is blue",
  hook: "It is not the ocean reflecting.",
  sections: [
    { heading: "The hook", body: "Light scatters off air molecules." },
    { heading: "The data", body: "Rayleigh scattering is stronger at short wavelengths." },
  ],
  cta: "Subscribe for more science.",
};

describe("scriptToMarkdown", () => {
  it("renders title, hook, numbered sections, and cta", () => {
    const md = scriptToMarkdown(script);
    expect(md).toContain("# Why the sky is blue");
    expect(md).toContain("> Hook: It is not the ocean reflecting.");
    expect(md).toContain("## 1. The hook");
    expect(md).toContain("Light scatters off air molecules.");
    expect(md).toContain("## 2. The data");
    expect(md).toContain("**CTA:** Subscribe for more science.");
  });

  it("orders sections by index and separates blocks with blank lines", () => {
    const md = scriptToMarkdown(script);
    const hook = md.indexOf("## 1. The hook");
    const data = md.indexOf("## 2. The data");
    expect(hook).toBeGreaterThanOrEqual(0);
    expect(data).toBeGreaterThan(hook);
    expect(md).toContain("## 2. The data\n\nRayleigh scattering");
  });

  it("omits hook/cta lines when empty", () => {
    const md = scriptToMarkdown({ ...script, hook: "", cta: "" });
    expect(md).not.toContain("Hook:");
    expect(md).not.toContain("CTA:");
    expect(md).toContain("# Why the sky is blue");
  });
});
