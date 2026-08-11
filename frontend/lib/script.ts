import type { ScriptOutput } from "./types";

export function scriptToMarkdown(script: ScriptOutput): string {
  const parts: string[] = [];
  parts.push(`# ${script.title}`, "");
  if (script.hook) parts.push(`> Hook: ${script.hook}`, "");
  script.sections.forEach((section, index) => {
    parts.push(`## ${index + 1}. ${section.heading}`, "", section.body, "");
  });
  if (script.cta) parts.push(`**CTA:** ${script.cta}`, "");
  return parts.join("\n");
}

export function downloadTextFile(filename: string, content: string): void {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
