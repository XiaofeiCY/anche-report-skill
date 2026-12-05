# Performance Report Assistant Skill

[English](README.md) | [简体中文](README.zh-CN.md)

An open-source Claude Code / Codex skill, published as `performance-report-assistant-skill`, for turning weekly notes, git commits, work logs, and Excel templates into polished performance reports.

Previously known as `anche-report-skill`.

This skill is designed for people who need to write recurring work updates or performance reviews, especially when the final output must fit a fixed company spreadsheet template.

## What It Helps With

- Weekly work summaries
- Monthly performance self-reviews
- Quarterly business or project reviews
- Promotion review and career-growth narratives
- Manager, leadership, or headquarters updates
- Customer-facing progress updates
- Excel-based performance forms where formatting must be preserved

## Why This Exists

Many workplace reports are not written from scratch. They are assembled from scattered evidence:

- weekly reports,
- project notes,
- tickets,
- meeting notes,
- git commits,
- product or engineering milestones,
- customer feedback,
- and fixed Excel forms.

Most AI-generated spreadsheets lose the original template style, which forces users to copy the content back into their company file manually. This skill uses a preview-first workflow:

1. Interview the user step by step.
2. Treat old reports and templates as structure/style references unless explicitly supplied as current evidence.
3. Present the complete evidence menu, including manual material, files, git, and supervised WeCom collection.
4. Draft and revise the report in the conversation.
5. Ask about export format and location only when the user explicitly requests a persistent file.
6. When exporting to a template, fill a copy rather than overwriting the original.

## Key Features

- Guided interview workflow for first-time users
- Audience-aware writing for managers, executives, partners, or customers
- Evidence-based summaries from weekly reports and git commit history
- Excel template preservation with `openpyxl`
- Explicit confirmation before modifying any workbook
- Support for Chinese workplace reports by default
- Reusable scripts for commit collection and Excel cell filling

## Repository Structure

```text
performance-report-assistant/
  SKILL.md
  agents/
    openai.yaml
  references/
    intake-questions.md
    git-evidence-rules.md
    report-patterns.md
    template-workflow.md
    excel-template-workflow.md
    wecom-smart-summary-collector.md
  scripts/
    collect_git_commits.py
    collect_wecom_smart_summary.py
    fill_excel_template.py
    resolve_report_period.py
    requirements-wecom.txt
```

## Installation

Copy the `performance-report-assistant` folder into your local skills directory.

Example for Claude Code / Codex environments that use `.agents\skills`:

```powershell
Copy-Item -Path ".\performance-report-assistant" -Destination "C:\Users\<your-user-name>\.agents\skills" -Recurse -Force
```

If your environment uses `.codex\skills`, copy it there instead:

```powershell
Copy-Item -Path ".\performance-report-assistant" -Destination "C:\Users\<your-user-name>\.codex\skills" -Recurse -Force
```

Restart Claude Code / Codex or open a new session after installation.

## Usage

After installation, ask:

```text
Use $performance-report-assistant to guide me step by step through a monthly performance review.
```

For Chinese reports:

```text
使用 $performance-report-assistant，一步一步采访我，帮我完成一份月度绩效汇报。
```

You can also reference the skill by path without installing it:

```text
Use E:\path\to\performance-report-assistant as the skill and guide me through a performance report.
```

## Recommended Workflow

1. Choose the report type: weekly summary, monthly review, quarterly review, promotion review, leadership update, or customer update.
2. Choose the audience: direct manager, senior leadership, cross-functional partners, customers, or non-expert stakeholders.
3. Provide the reporting period.
4. Provide a blank template, an old report as a formatting reference, or choose no template. Old template content is not current evidence.
5. Select any current evidence sources: direct notes, pasted text, files, git repositories, supervised WeCom Smart Summary, or no additional source.
6. Review and revise the full in-conversation preview.
7. If a persistent artifact is needed, request export and confirm its absolute output path.
8. For fixed templates, confirm the exact fields to change and fill a copy of the original.

## Excel Template Safety

When an Excel template is provided, the skill instructs the agent to:

- inspect before editing,
- list planned sheet/cell/section changes,
- avoid formulas, score fields, approval fields, signature areas, headers, styles, borders, and merged-cell structures,
- wait for explicit confirmation,
- write to a copied workbook instead of overwriting the original file.

## Scripts

### `collect_git_commits.py`

Collect git commits across one or more repositories. Without `--output`, evidence is printed to stdout for preview.

```bash
python scripts/collect_git_commits.py --repo C:\path\repo --since 2026-05-01 --until 2026-06-01
```

Add `--output <absolute-path>` only after the user explicitly requests a persistent evidence file.

### `fill_excel_template.py`

Fill mapped values into a copied Excel template while preserving workbook structure and styling.

```bash
python scripts/fill_excel_template.py --template template.xlsx --mapping mapping.json --output filled.xlsx
```

Mapping example:

```json
{
  "Performance Review!C6": "Completed the core project delivery and documented a reusable process.",
  "Performance Review!C7": "Next month plan..."
}
```

Chinese mapping example:

```json
{
  "绩效自评!C6": "本月重点完成...",
  "绩效自评!C7": "下月计划..."
}
```

### `resolve_report_period.py`

Resolve relative periods such as "this week", "last week", "this month", and "last month" into exact date ranges. Weekly reports default to a Monday-Friday workweek unless natural-week mode is explicitly requested.

```bash
python scripts/resolve_report_period.py --period last-week --today 2026-06-09
```

Natural-week example:

```bash
python scripts/resolve_report_period.py --period last-week --today 2026-06-09 --week-mode natural
```

## Search Keywords

performance-report-assistant-skill, performance report assistant skill, performance report assistant, anche-report-skill, anche report skill, Claude Code skill, Codex skill, AI agent skill, performance review assistant, performance report skill, work report assistant, weekly report summarizer, Excel template filling, Chinese performance review, self-review generator, git commit work summary, stakeholder update, workplace report automation.

## Limitations

- Enterprise WeChat / WeCom reports cannot always be fetched automatically. Access depends on authorization, connectors, browser automation, or exported text.
- Enterprise WeChat desktop collection defaults to the Intelligent Assistant (大圆) route on macOS and Windows. Live runs require explicit user authorization and active supervision. The collector stops when it cannot verify the window, the current response, or the copied result. The availability of client controls varies by version. [Setup and capabilities](performance-report-assistant/references/wecom-smart-summary-collector.md)
- Complex Excel templates may still require human confirmation for cell mapping.
- Excel filling supports `.xlsx`, `.xlsm` (macro-preserving), `.xltx`/`.xltm` (template to workbook). `.xls` is not supported and requires prior conversion.
- The skill currently focuses on guided workflow and template-safe filling. More advanced automatic template scanning can be added later.

## Roadmap Ideas

- Add an Excel template scanner that proposes candidate fill cells automatically.
- Add example fixtures for common performance-review templates.
- Add role-specific writing modes for engineering, product, QA, operations, project management, and sales.
- Add configurable personal or team writing-style profiles.

## 中文简介

`performance-report-assistant` 是一个面向 Claude Code / Codex 的开源 skill，用来把周报、git commit、项目记录和 Excel 模板整理成可提交的工作汇报。

它的核心不是替某一个人写绩效，而是提供一个通用流程：先采访用户，再读取模板，确认拟修改位置，最后把内容写入原始模板副本，尽量保留 Excel 样式和结构。
