/**
 * dataset — pi extension that expands ds notations in the user's prompt.
 *
 * All logic lives in Python (`python -m dataset_skill hook ...`); this file only wires pi's
 * lifecycle events to it.
 *
 * - session_start: fetch the <skill-notation-key> declaration once.
 * - before_agent_start: on the first user prompt of a session, add the declaration; on every
 *   user prompt, add a <skill-notation> block for each notation (ds:sales).
 *
 * Context is returned as a `message` (added at the end of the conversation), never by editing
 * the system prompt, so the cached prompt prefix stays valid.
 *
 * Configuration is read by the Python side from the environment pi runs in:
 * DATASET_SKILL_DB, DATASET_SKILL_DECLARATION, DATASET_SKILL_INSTRUCTION. DATASET_SKILL_HOME is where
 * dataset-skill lives (default ~/.agents/skills/dataset-skill).
 *
 * Autocomplete (triggered by a `^` sigil) is deferred; see PROMPT.md.
 *
 * Install: symlink this file into pi's extensions directory and run /reload.
 */

import { spawnSync } from "node:child_process";
import * as os from "node:os";
import * as path from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const skillHome =
	process.env.DATASET_SKILL_HOME || path.join(os.homedir(), ".agents", "skills", "dataset-skill");
const srcDir = path.join(skillHome, "src");

function runHook(event: "session-start" | "prompt", input = ""): string {
	const result = spawnSync("python3", ["-m", "dataset_skill", "hook", event, "--format", "text"], {
		input,
		encoding: "utf8",
		timeout: 5000,
		env: { ...process.env, PYTHONPATH: srcDir },
	});
	if (result.status !== 0 || typeof result.stdout !== "string") return "";
	return result.stdout.trim();
}

export default function datasetExtension(pi: ExtensionAPI) {
	let declaration = "";
	let declarationSent = false;

	pi.on("session_start", async () => {
		declaration = runHook("session-start");
		declarationSent = false;
	});

	pi.on("before_agent_start", async (event) => {
		if (event.messageType !== "user") return;

		const parts: string[] = [];
		if (!declarationSent && declaration) {
			parts.push(declaration);
			declarationSent = true;
		}
		const expanded = runHook("prompt", event.prompt);
		if (expanded) parts.push(expanded);
		if (parts.length === 0) return;

		return {
			message: {
				customType: "dataset-context",
				content: parts.join("\n\n"),
				display: Boolean(expanded),
			},
		};
	});
}
