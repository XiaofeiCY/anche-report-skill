# Project Status

## 当前交接（2026-12-05）

- Mac 新版大圆的快捷键入口、窄窗侧栏入口和真实月度长任务已通过真机验收。
- Windows 真机验收因目前没有可用的 Windows 环境而暂挂。恢复时先核对安装版本，再验证入口、窄窗回退和完整采集。
- Mac 已提交请求的续取通过离线检查，待一次受监督的真机验证。指定会话采集按需验收，日常月度统计沿用旧版提示词和报告日期。

## 长任务本地等待（2026-12-05，Mac 真机通过）

- 11 月正式采集用旧版提示词只提交了一次。大圆超过原 180 秒等待上限后继续执行，最终通过接续复制取回明细。新版默认在本机最多等 30 分钟，三分钟只记本地状态。识别当前回答的执行状态和标识，稳定后才在当前回答区域滚动并验证剪贴板。
- 达到总时限返回「待取回」和本次标识。原会话仍打开时，可在后续授权运行通过 `--resume-fingerprint` 核对并接续原请求。默认提示词未改。
- 新版离线测试 30 项通过，含模拟等待超过 12 分钟、自动滚动和复制、到时保留标识，以及按标识接续。
- 经用户授权，使用旧版提示词采集 2026 年 10 月的真实工作明细。Mac 真机一次提交，从提交到复制校验耗时 218 秒。脚本跨过原 180 秒上限，自动滚动一次并验证本次标识，全程无需人工操作。诊断：`20261205-154541-P49B`。Windows 长任务和指定会话范围仍待验收。

## Mac 完整采集（2026-12-05，连续真机验收通过）

- 后续独立授权的新会话测试一次连续跑通。采集器自动接管大圆、新建会话、输入和校验提示词、验证 Mac 无名称发送箭头、单次提交、等待生成、验证复制页和剪贴板。本次标识和新的固定测试文本均通过二次核验。诊断：`20261205-145950-2V9W`。实际会话范围和 Windows 仍待单独验收。

- 用户在场并授权一次固定测试文本的完整链路测试。大圆窗口接管、新建会话、粘贴及读取本次标识先通过。实际发送控制由 macOS 暴露为无名称的辅助功能按钮。已用输入区相邻位置、尺寸、唯一可按控件和向上箭头局部截图复核，再提交同一份草稿，未重复生成。
- 大圆回答和输入框的原生角色均可能为 `AXTextArea`。现按消息行与底部编辑区区分，在当前回答所在行匹配复制按钮。随后复制同一份已生成回答，核对剪贴板更新、原请求精确标识和固定文本均通过。
- 首次测试在一个会话内分阶段恢复后完成。`20261205-145158-PDAP` 为草稿，`20261205-145446-B1MF` 为同一草稿提交，`20261205-145651-MEIM` 为同一回答复制成功。

## 入口尺寸适配（2026-12-05，Mac 侧栏真机通过）

- 快捷键或当前侧栏控件可用时保留窗口尺寸。侧栏控件未找到时，主窗口尝试放大一次，并用新尺寸重新读取控件和 OCR。已确认归属的大圆弹窗也可在输入区未识别时单独尝试放大一次。
- Windows 使用原生最大化，激活非最小化窗口时保留现有尺寸。macOS 调整当前显示器可用区域内的 AX 尺寸与位置，保留普通窗口模式。调整期间核对同一前台窗口，尺寸稳定后重新定位控件。
- 新版离线测试 22 项通过，覆盖快捷键未唤起、放大后重新取坐标、OCR 使用新区域、独立弹窗和两个平台的窗口 API。Mac 原生 AX 参数桥接已通过无桌面操作的检查。
- Mac 已在用户授权和监督下，用 `--entry-only --assistant-hotkey off` 通过侧栏真机验收。客户端将本次准备的窄窗限制在 960×949，脚本自动放大至 1625×1137，走侧栏唤起并验证大圆窗口。成功诊断：`20261205-144800-7CKP`。日志可确认侧栏路线和尺寸变化，未细分识别使用 AX 控件还是 OCR。本轮未输入提示词、生成总结或读取剪贴板。Windows 窄窗入口和两平台完整采集仍待真机验收。

## 企微大圆跨平台迁移（2026-12-05，Mac 入口验收通过）

- 用户授权 Codex 直接实现，用户负责验收。目标是 macOS 和 Windows 都从新版「智能助理 · 大圆」完成采集，用户在每次真机运行前授权并监督，运行中不参与界面判断。
- 默认采集入口已切换到大圆，支持接管已打开的独立窗口、使用已确认快捷键或匹配侧栏入口。macOS 默认双按 `Option`，Windows 快捷键默认关闭，须按目标客户端实测后通过参数配置。旧 Windows 智能总结可通过 `--legacy-smart-summary` 显式运行。
- 共用流程检查窗口和输入焦点，新建会话，通过本次标识验证提示词和复制结果，并保持默认 stdout、显式导出及诊断保留规则。`--assistant-context` 只校验已显示的来源标签，实际覆盖范围与新版选源界面仍待真机验证。
- Mac 临时环境完成依赖安装、包一致性检查、原生 AX 几何接口和 OCR 冒烟检查。离线通过新版流程 14 项和原有预览契约 127 项。
- Mac 已在用户本轮授权和监督下通过 `--entry-only`。真机发现企微可启动同一应用包的多个进程，且助理弹窗没有窗口标题，`新建会话` 由辅助功能接口暴露为文字而非按钮。修正后从普通消息页用双按 `Option` 打开大圆，通过标题区域文字、导航文字和唯一的底部输入框验证并接管独立窗口。成功诊断：`20261205-140743-YZVW`。
- 本次真机只验收入口，未提交提示词或读取剪贴板。Mac 的侧栏/OCR 备用入口、Mac 完整采集、Windows 新版入口及完整采集仍待逐次授权后验证。Mac 侧栏 OCR 仍需单独核对屏幕录制权限。

## Current Collaboration Update (2026-10-12)

- The user explicitly assigned this WeCom Smart Summary iteration to Codex for direct implementation; the user will perform acceptance. This overrides the default Claude handoff for this iteration only.
- Current phase: navigation entry implementation and supervised entry-only test accepted by the user on 2026-10-12. The user authorized committing and pushing this iteration to the remote. No full summary collection was performed.
- Per-run live WeCom collection still requires fresh explicit authorization and active user supervision. Implementation authorization alone does not authorize a live collection run.
- Initial code inspection found review candidates: a calibrated fixed entry probe after UIA/OCR failure; proportional input targeting when OCR hints are missing; old diagnostic cleanup when reusing an explicit run directory; stage-boundary rather than continuously enforced global timeout checks.
- Approved scope: replace fixed entry probe with exact visible UIA/OCR label localization, recheck before clicking, verify the destination content page, and stop on missing/ambiguous/changed targets. No changes to generation, copying, input targeting, diagnostic cleanup, or timeout policy.
- Implementation: UIA searches only the selected window and navigation envelope; OCR uses a dedicated navigation crop rather than summary history. OCR labels are re-read before clicking. Destination checks are bounded to three attempts without repeated clicks. Entry failures are propagated to the main state machine.
- Offline navigation validation: 9 tests passed, covering reordered positions, missing/partial/ambiguous labels, foreground changes, label changes, wrong destination, tainted screenshot, and UIA success. Existing copy regression: 43 passed, 0 failed. Python syntax compilation passed.
- Broader preview-first contract validation was attempted but aborted with Windows PermissionError in its sandbox temporary directory; it did not complete and is not counted as passed. Diff whitespace check passed.
- The user subsequently requested direct execution for acceptance of the entry feature. Added `--entry-only` to execute the shared entry action without prompt paste, summary generation, clipboard access, or diagnostic cleanup. No full collection is authorized by this request.
- Live findings and fixes: sandbox execution could not foreground WeCom; execution outside the sandbox could. Corrected the UIA traversal call to `WalkControl(maxDepth=6)` after inspecting the installed API. EasyOCR missed small navigation labels; a saved-image check confirmed RapidOCR recognition, so navigation OCR now enlarges labels 3x, prioritizes RapidOCR, and converts coordinates back to original pixels.
- Updated navigation regression after live fixes: 10 tests passed, including enlarged-image coordinate conversion. Diff whitespace check passed.
- Successful run: `C:\Users\Lenovo\AppData\Local\Temp\wecom_runs\20261012-104343-0JQK`. Shared entry action used OCR, clicked the detected label, and classified the destination as `summary_input_page`. Final state: Smart Summary input page; no prompt pasted, generation started, or results copied. Failed diagnostics were retained without cleanup.
- Remaining limitation: navigation search still uses the left 17% envelope; hidden/renamed entries or large structural redesigns stop safely and require manual entry. Offline mocks do not establish live UI compatibility.
- Next step: commit and push the accepted iteration. Actual hidden/ambiguous-entry live scenarios have not been exercised; their fail-safe behavior is covered by offline mocks. The installed Claude skill has not been synchronized by this iteration. Full collection regression and installed-skill synchronization remain follow-ups outside this commit/push request. The July baseline below remains historical.

## Current Handoff Snapshot (2026-07-20)

Project entry: `AGENTS.md`

Do not recreate `CLAUDE.md` or `AGENT.md`.

Current state:

- No pending Claude task.
- The interview/template-isolation/preview-first/output-lifecycle refactor was accepted on 2026-07-20.
- The source skill and installed Claude skill are synchronized: 24 files on each side, with no missing, extra, or
  SHA256-mismatched files.
- Project reduction was completed on 2026-07-20: the completed task handoff and six installed-only historical test
  files were removed; multi-round acceptance history was consolidated into this snapshot.
- No WeCom diagnostic run, Python cache, or acceptance-test directory is retained.
- No live WeCom automation was run during acceptance or reduction.

## Current Product Contract

### Interview and evidence isolation

- Initialize a new task-local state for every report request.
- Confirm, in order and only when missing: report type, audience, exact period, template role, evidence sources, special
  requirements, then draft.
- Conversation memory may suggest stable style preferences but is never current evidence by default.
- Old reports, outputs, traces, WeCom results, and git statistics enter current evidence only when their period matches
  or the user explicitly opts in.

### Templates and references

- An old report explicitly described as a template/reference is `reference_only` immediately.
- Extract structure, formatting, tone, and granularity only. Never reuse its work items, names, dates, metrics, risks,
  conclusions, or plans.
- Do not ask whether template data is current after the user already classified it as a template/reference.
- Templates and accepted drafts remain current-task references unless the user explicitly approves broader persistence.

### Evidence menu

Present the complete multi-select menu after report type, audience, period, and template role are known:

- direct description or pasted text;
- uploaded/local files;
- git repositories;
- user-supervised WeCom Smart Summary collection;
- other user-specified sources;
- no additional evidence.

### Preview and export

- Default to a full in-conversation preview and revise there.
- Do not ask for an output location before the user explicitly requests save/export/fill-copy.
- Git collection is stdout-only without `--output`.
- WeCom collection is stdout-first without `--output`/`--output-json`.
- When export is requested, confirm the absolute output path immediately before writing. Never overwrite a supplied
  template; write a copy and preserve protected structure.

### Git evidence

- Full clone is the default; shallow clone requires explicit opt-in.
- Confirm repositories, period, branch scope, and author scope before collection.
- Local fallback requires matching origin and explicit disclosure.
- Never infer repositories or work facts from `reference_only` materials.

### WeCom automation

- Full-auto is Windows-only, user-supervised, and explicitly authorized per run. Do not advertise it as unattended,
  cross-environment stable, or compatible with every WeCom UI.
- Use `python -u` so stage progress is visible.
- Without an explicit diagnostics directory, use `%TEMP%\wecom_runs\<run-id>`.
- Success cleans only the current owned diagnostics path; failure retains one run bundle with `failure_summary.md`.
- Never silently delete failure diagnostics. Cleanup after failure requires separate authorization.
- Preserve foreground/page-state/click/scroll guards and exact final clipboard fingerprint verification.
- If copying becomes unstable, first obtain the failed run's `--screenshot-dir` and inspect `trace.jsonl`, `ocr/`, and
  `regions/`; do not start with live retry or coordinate guessing.

## Accepted Verification Baseline

- Output-location safety accepted.
- Git stdout-only behavior accepted.
- WeCom prompt-only file-free behavior accepted.
- WeCom progress flush/`python -u`, diagnostics policies, success cleanup, and failure retention accepted.
- Bottom action-bar copy search and exact fingerprint verification accepted.
- Preview-first contract validator accepted after reduction: 127 PASS, 0 FAIL, 0 SKIP, 3 dependency BLOCKED in the
  bundled environment used by Codex.
- Collision testing confirmed pre-existing sibling failure bundles survived byte-for-byte while only validator-owned
  paths were cleaned.

The 3 BLOCKED checks required unavailable `cv2`/`yaml`; they were reported honestly rather than counted as PASS.

## Retained Outputs

These four user-accepted deliverables remain intentionally:

```text
outputs/weekly_report_2026-06-29_2026-07-03.md
outputs/weekly_git_stats_2026-06-29_2026-07-03.md
outputs/wecom_summary_live_2026-06-29_2026-07-03.md
outputs/wecom_summary_live_2026-06-29_2026-07-03.json
```

They are historical deliverables, not automatic evidence for a new period.

## Reduction Record (2026-07-20)

Removed after consolidation:

- `docs/tasks/2026-07-17-interview-preview-output-lifecycle-refactor.md`;
- empty `docs/tasks/` directory;
- installed-only `mini_commits.md` and `pc_commits.md`;
- four installed-only `outputs/wecom_summary_test*` Markdown/JSON test files;
- `_validate_ocr_fingerprint_success.py`, which required deleted historical run data and wrote a report into project
  `outputs/`;
- `_validate_plus_fix.py`, whose cases all depended on deleted historical run directories and only produced SKIP;
- the hard-coded external A7K2 diagnostic-path assertions from `_validate_copy_fix.py`; its self-contained bottom-action
  regression remains and passes 43/43;
- obsolete multi-round acceptance narratives from the former `docs/status.md`.

Retained intentionally:

- runtime scripts and focused maintenance validators;
- WeCom templates and extraction/trace-analysis utilities;
- current references and bilingual README files;
- four accepted report outputs listed above.

## Next Step

- For a new report period, reconfirm report type, audience, exact period, template role, and evidence sources. Preview in
  conversation before discussing export.
- For WeCom collector maintenance, read `performance-report-assistant/references/wecom-smart-summary-collector.md` and
  do not run live automation without fresh supervision and authorization.
