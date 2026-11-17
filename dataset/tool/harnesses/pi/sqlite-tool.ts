/**
 * sqlite-tool — pi extension that registers the sqlite_resolve tool.
 *
 * The tool pattern: nothing is added to the context. The model sees one tool, whose description
 * lists the ds notation's forms, finds a notation in the user's message, and calls the tool with
 * it. The tool returns the expanded form, or why the notation could not be resolved.
 *
 * All logic lives in Python (`python -m sqlite_tool`); this file only registers the tool from
 * `python -m sqlite_tool definition` and runs `python -m sqlite_tool resolve <notation>`.
 *
 * Configuration, from the environment pi runs in:
 *   SQLITE_TOOL_DB    the SQLite database to resolve against
 *   SQLITE_TOOL_HOME  where dataset/tool lives (default: two directories above this file,
 *                     following a symlink)
 *
 * Install: symlink this file into pi's extensions directory and run /reload.
 */

import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

function toolHome(): string {
	if (process.env.SQLITE_TOOL_HOME) return process.env.SQLITE_TOOL_HOME;
	const here = fs.realpathSync(fileURLToPath(import.meta.url));
	return path.resolve(path.dirname(here), "..", "..");
}

function runTool(args: string[]) {
	return spawnSync("python3", ["-m", "sqlite_tool", ...args], {
		encoding: "utf8",
		timeout: 10000,
		env: { ...process.env, PYTHONPATH: path.join(toolHome(), "src") },
	});
}

export default function sqliteToolExtension(pi: ExtensionAPI) {
	const loaded = runTool(["definition"]);
	if (loaded.status !== 0 || typeof loaded.stdout !== "string") {
		console.error(`sqlite-tool: could not load the tool definition: ${loaded.stderr || loaded.error}`);
		return;
	}
	const definition = JSON.parse(loaded.stdout) as { name: string; description: string; parameters: object };

	pi.registerTool({
		name: definition.name,
		label: "SQLite notation",
		description: definition.description,
		parameters: definition.parameters as never,

		async execute(_toolCallId, params: { notation: string }) {
			const result = runTool(["resolve", String(params.notation ?? "")]);
			if (result.status !== 0 && result.status !== 1) {
				throw new Error(`sqlite_resolve failed to run: ${result.stderr || result.error}`);
			}
			return {
				content: [{ type: "text", text: result.stdout.trim() }],
				details: undefined,
				isError: result.status === 1,
			};
		},
	});
}
