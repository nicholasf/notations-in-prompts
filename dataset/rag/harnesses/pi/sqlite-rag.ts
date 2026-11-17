/**
 * sqlite-rag — pi extension that adds retrieved context to every user message.
 *
 * The RAG pattern: on each user message, the message is embedded and the chunks of the database
 * most similar to it are added to the context, in a <retrieved-context> block, before the model
 * runs. There is no notation: the whole message is the query.
 *
 * All logic lives in Python (`python -m sqlite_rag hook --format text`); this file only wires
 * pi's before_agent_start event to it. The block is returned as a `message` (added after the
 * user's), never by editing the system prompt.
 *
 * Configuration, from the environment pi runs in:
 *   SQLITE_RAG_INDEX   the index (JSON) built by `python -m sqlite_rag index`
 *   SQLITE_RAG_OLLAMA  the Ollama server that embeds the message
 *   SQLITE_RAG_TOP_K   how many chunks to add (default 5)
 *   SQLITE_RAG_HOME    where dataset/rag lives (default: two directories above this file,
 *                      following a symlink)
 *
 * Install: symlink this file into pi's extensions directory and run /reload.
 */

import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

function ragHome(): string {
	if (process.env.SQLITE_RAG_HOME) return process.env.SQLITE_RAG_HOME;
	const here = fs.realpathSync(fileURLToPath(import.meta.url));
	return path.resolve(path.dirname(here), "..", "..");
}

function retrieve(message: string): string {
	const result = spawnSync("python3", ["-m", "sqlite_rag", "hook", "--format", "text"], {
		input: message,
		encoding: "utf8",
		timeout: 60000, // the first message may wait for the embedding model to load
		env: { ...process.env, PYTHONPATH: path.join(ragHome(), "src") },
	});
	if (result.stderr) console.error(result.stderr.trim());
	if (result.status !== 0 || typeof result.stdout !== "string") return "";
	return result.stdout.trim();
}

export default function sqliteRagExtension(pi: ExtensionAPI) {
	pi.on("before_agent_start", async (event) => {
		if (event.messageType !== "user") return;
		const retrieved = retrieve(event.prompt);
		if (!retrieved) return;
		return {
			message: { customType: "sqlite-rag", content: retrieved, display: true },
		};
	});
}
