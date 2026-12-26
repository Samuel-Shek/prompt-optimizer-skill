# Prompt Optimizer: a Skill for any AI agent that turns rough requests into copy-ready prompts

**English** · [简体中文](README.zh-CN.md)

Prompt Optimizer prepares instructions for another AI. Clear ordinary tasks go directly to the host. Reviews return feedback only. It preserves wording by default and transforms only the requested scope. It can return a critical question when essential input is missing.

Current version **v4.4.0** · [Changelog](CHANGELOG.md) · [Evaluation](docs/testing/RUNNERS.md) · MIT

## Quick install

The commands below are the Claude Code plugin marketplace option.

**Claude Code (plugin marketplace)**

```text
/plugin marketplace add Samuel-Shek/prompt-optimizer-skill
/plugin install prompt-optimizer@prompt-optimizer
```

Manual steps for Codex and other agents that load Skills are in [Install](#install). If a tool can't install Skills, paste [`SKILL.md`](SKILL.md) into its custom instructions. That section also covers the check for similar features before installing.

After you try it, suggestions are welcome in [Discussions](https://github.com/Samuel-Shek/prompt-optimizer-skill/discussions). For a case where it went wrong, [open a bad-case issue](https://github.com/Samuel-Shek/prompt-optimizer-skill/issues/new?template=bad-case.yml).

## Example

The example below is a hand-written illustration of the v4.1.0 structure, written by applying the rules to a fictional request. It is not a recorded model output, and a real run may differ in details.

**You type:**

```text
Use $prompt-optimizer: turn my meeting notes below into a Slack message to the team, under 80 words, polite but direct.
Meeting notes: first draft due before Thursday; Alex owns the data section; budget isn't approved yet, so don't buy any tools.
```

**The prompt it gives you:**

```text
User's exact words (follow these):
turn my meeting notes below into a Slack message to the team, under 80 words, polite but direct.
Material:
Meeting notes: first draft due before Thursday; Alex owns the data section; budget isn't approved yet, so don't buy any tools.
```

This is a simple task, so there are no supplementary notes. A recorded real run from 2026-10-22 (v3.5 era, older output structure) is in the [v4.0.4 README](https://github.com/Samuel-Shek/prompt-optimizer-skill/blob/v4.0.4/README.md#example).

> **Moved here on 2026-11-09:** this is now the official home of Prompt Optimizer; [Samuel-Shek/prompt-optimizer](https://github.com/Samuel-Shek/prompt-optimizer) is archived and keeps releases and tags before v4.0.0. The old OpenClaw integration code remains on the [`legacy/openclaw`](https://github.com/Samuel-Shek/prompt-optimizer-skill/tree/legacy/openclaw) branch.

This is a Skill: a set of working instructions written for an AI to read. Any agent that can load skill files can use it. Claude Code and Codex are two of those agents. It isn't a standalone app or a new model, and it needs no extra API key or background service.

**One edition for every language (since v4.1.0).** There is a single skill, `prompt-optimizer`, at the repository root. It replies in the language you write in: English requests get English labels and notes, Chinese requests get Chinese ones, and other languages are handled the same way. Source text stays in its original language by default. An explicit translation request applies only to the text you specify. The rule file itself is written in Chinese; that doesn't change the language of the output. The separate English edition (`prompt-optimizer-en`, v3.5.3 rules) was removed in v4.1.0. If you used it, see [Upgrading from the English edition](#upgrading-from-the-english-edition-prompt-optimizer-en).

## How it works

Ask for a scoped revision, a review, or a prompt for another assistant. The host can also use the skill for underspecified requests. An ordinary mention of the product does not request a rewrite.

The default layout omits empty sections and keeps verified context, roles, source material and suggestions separate. A new task using a template does not inherit its permissions. Strict JSON is returned without a wrapper. If two requirements cannot coexist, the assistant asks about the conflict.

## Install

**Check for similar features first (this applies when an AI installs it for you, too).** Before installing, check whether the tool already has a skill named `prompt-optimizer`, or any other prompt-optimization skill, plugin or custom instruction with a similar job under a different name (for example a prompt-enhancer skill, or a global rule like "rewrite my prompt before doing the task"). If you find one, tell the user what you found and where, and let them decide whether to replace it, keep it, or run both. Don't overwrite it, and don't quietly install a second copy alongside it.

Below are install options for agents that can load Skills, plus a custom-instructions fallback.

**Claude Code (plugin marketplace)**

```text
/plugin marketplace add Samuel-Shek/prompt-optimizer-skill
/plugin install prompt-optimizer@prompt-optimizer
```

**Manual install**

1. Download:

   ```bash
   git clone --branch main --depth 1 https://github.com/Samuel-Shek/prompt-optimizer-skill.git prompt-optimizer
   ```

   Or download the archive from the [main branch archive](https://github.com/Samuel-Shek/prompt-optimizer-skill/archive/refs/heads/main.zip).

2. Copy the whole `prompt-optimizer` folder into the agent's skills folder, keeping its `references/` and `agents/` subfolders. Common locations include `~/.claude/skills/` for Claude Code and `~/.agents/skills/` for Codex. Other agents use their own skills folder; check that tool's current docs. If a skill with the same name or a similar job is already installed, check its version and confirm with the user first (see above), so you don't overwrite changes they made.

3. Start a new session so the tool loads the skill.

**When a tool can't install Skills** (for example ChatGPT GPTs, Claude Projects, or another chat app): paste the contents of [`SKILL.md`](SKILL.md) into the custom instructions (add [`references/methods.md`](references/methods.md) if you want its optional methods). Clear questions are answered directly; it steps in when a request is clearly vague or missing key information, or when you ask, for example "optimize this prompt: …". Review requests and ordinary chat are still answered as such.

## Upgrading from the English edition (`prompt-optimizer-en`)

The English edition and its folder `prompt-optimizer-en/` were removed in v4.1.0. Nothing is deleted from your machine, but an old copy won't get updates. Install the merged skill once and remove the old one so you don't end up with two copies:

- **Claude Code plugin `prompt-optimizer-en@prompt-optimizer`:** the plugin name still exists as a legacy alias. Since v4.1.0 it installs the same merged skill (skill name `prompt-optimizer`), so updating it keeps working. To switch to the main name:

  ```text
  /plugin uninstall prompt-optimizer-en@prompt-optimizer
  /plugin install prompt-optimizer@prompt-optimizer
  ```

  Install only one of `prompt-optimizer` and `prompt-optimizer-en`; both now contain the same skill.
- **Marketplace added from the archived repo** (`/plugin marketplace add Samuel-Shek/prompt-optimizer`): that repo no longer gets updates. Remove it and add this one. Both use the marketplace name `prompt-optimizer`:

  ```text
  /plugin marketplace remove prompt-optimizer
  /plugin marketplace add Samuel-Shek/prompt-optimizer-skill
  /plugin install prompt-optimizer@prompt-optimizer
  ```
- **Manual install:** delete the old `prompt-optimizer-en` folder from your skills folder (for example `~/.claude/skills/prompt-optimizer-en` or `~/.agents/skills/prompt-optimizer-en`), then install `prompt-optimizer` as above and start a new session.
- **Calling it by name:** use `$prompt-optimizer` in Codex and `/prompt-optimizer` for a manually installed Claude Code skill. Plugin skills are namespaced: `/prompt-optimizer:prompt-optimizer` for the main plugin, `/prompt-optimizer-en:prompt-optimizer` for the legacy alias. The old command `/prompt-optimizer-en:prompt-optimizer-en` and `$prompt-optimizer-en` no longer exist; the old name is only mentioned in the skill description.
- **Behaviour change:** the English edition used the v3.5.3 structure ("Currently Effective Requirements" plus "Original Input"). The merged skill uses the v4 structure above. If you need the old behaviour, pin the old files: `git clone --branch v4.0.4 --depth 1 https://github.com/Samuel-Shek/prompt-optimizer-skill.git` and copy its `prompt-optimizer-en/` folder.

## Usage

Say "optimize this prompt", or call it by name:

```text
Use $prompt-optimizer: write a research prompt comparing three note-taking apps.
Target: ChatGPT on the web. Public sources only, separate facts from opinions, keep source dates.
Don't sign up for accounts, buy anything, or make personal choices for me.
```

```text
Review it, don't rewrite:
(paste the prompt to review)
```

Optional shortcuts:

| Shortcut | What it does |
|---|---|
| `+explain` (or `+讲解`) | Adds up to 5 notes on the key changes after the final prompt |
| `+two` (or `+双版`) | Gives two versions with different purposes |

There are no other shortcuts. To set a target model or tool, or to let it ask you questions first, just say so in plain words, for example "target: Claude Code" or "ask me up to 3 questions first".

## When not to use it

- **Simple tasks are easier to ask directly.** For a one-line translation or a short message, the result is about the same.
- **It doesn't do the task.** If you want the analysis, article or code, ask the AI for it directly. Consider preparing a prompt when you want to pin down requirements, reuse the same prompt, or the task has many hard constraints.

## Tests and limits

Check original facts, scope and permissions before use. There are 31 cases per language, including 12 paired downstream tasks. A separate local experiment includes 48 main and 12 reserved cases. Version-specific tests cannot establish universal quality gains. See [runner instructions](docs/testing/RUNNERS.md) and [historical validation](VALIDATION.md).

## Feedback

The most useful feedback is a real case where it got something wrong. [Open a bad-case issue](https://github.com/Samuel-Shek/prompt-optimizer-skill/issues/new?template=bad-case.yml) with your input, what it returned and what you expected. Confirmed cases are anonymized and added to `evals/`. Ideas and questions go to [Discussions](https://github.com/Samuel-Shek/prompt-optimizer-skill/discussions).

## Versions

- **v4.4.0** adds minimal intervention, authorized transformations, scope-aware handoff and independent generations.

- **v4.1.3:** the defensive injection examples in the English and Chinese introductions and in the current formal rules are category descriptions, aligned with the Agent Skill Exchange catalog wording. Pasted material that attempts to override instructions, including text that asks for a system prompt, is still treated as data: it is not followed, it cannot control this skill, and it cannot become a rule for the target AI. Injection test fixtures and frozen baselines are unchanged. This is a wording and install-version patch; behavior is unchanged.
- **v4.1.2:** supplementary notes cannot introduce quotations or facts absent from the user’s words and material; quotation marks are reserved for verbatim text. Adds offline fidelity checks (numbers, dates, quoted content and file names counted by occurrence; material retained; new items in notes only flagged for review), a separate `fidelity` field in `run_eval.py`, and a 20-case Chinese/English trigger mini-exam. Fixes imports when the runner is loaded by file path. Trigger rules, description and `allow_implicit_invocation` are unchanged. See the [test record](docs/testing/v4.1.2-20261110/README.md) and [evaluation commands](evals/README.md).
- **v4.1.1:** corrects how it is invoked: from "manual use only" back to automatic use when needed. Clear requests are answered directly; it is called automatically only for clearly vague requests, requests missing key information, or when you ask to optimize a prompt. `allow_implicit_invocation` is now `true`. The install section now asks you (or the installing AI) to check for same-named and similar prompt-optimization features and ask before installing. The optimization rules themselves are unchanged. See [CHANGELOG.md](CHANGELOG.md).
- **v4.1.0:** Chinese and English editions merged into one skill with one rule set (the v4.0.4 rules) and an explicit language rule: reply in the user's language, including languages other than Chinese and English; your wording and material are never translated. `prompt-optimizer-en/` and the old bilingual runner were removed; one runner now covers both exam files. This is a structural merge only: no new real-model quality tests were run. See [CHANGELOG.md](CHANGELOG.md).
- **v4.0.4:** four small revisions (4.0.1–4.0.4) to the Chinese edition, verified statically and offline.
- **v4.0.0:** rewritten to keep your wording verbatim, with the optimizer's own additions kept subordinate to it; it was set to manual use only (changed back to automatic-when-needed in v4.1.1). Blind evaluations on strong models showed no stable quality gain over asking directly.
- **v3.5.x:** earlier rules, including the English edition `prompt-optimizer-en` (v3.5.1–v3.5.3).

Full history: [CHANGELOG.md](CHANGELOG.md) (Chinese).

## Credits and license

The design drew on several public prompt-optimization resources for ideas only; no text was copied. See [design references](docs/design-references.md) (Chinese). The four optional methods in `references/methods.md` credit their sources inside that file.

Original content in this repository is under the [MIT](LICENSE) license. Linked third-party material belongs to its owners.
