# webseo-tools

A collection of small, project-agnostic SEO tools.

## Tools

- [`indexnow/`](./indexnow) — Submit URLs to IndexNow (Bing, Yandex, Seznam, Naver, Yep) in parallel, with key-file preflight and local submission history.

## Use as Claude Code skills

Each subdirectory is a self-contained Claude Code skill. To install:

```bash
git clone git@github.com:tiankonglan/webseo-tools.git
ln -s "$PWD/webseo-tools/indexnow" ~/.claude/skills/indexnow
```

Or copy directly:

```bash
cp -r webseo-tools/indexnow ~/.claude/skills/
```

Then invoke with `/indexnow` inside Claude Code.

## Use standalone (no Claude)

Each tool's script runs with stdlib only — no `pip install`. See each tool's `SKILL.md` for CLI usage.
