# 人工审核任务：中英对照

覆盖65个任务及20个理解案例的参考判断。按钮保留英文名称，以便在原图中定位。译文仅用于阅读，图片和原始评测输入保持不变。

集合哈希：`08253d03dbcdcf14cb9c397ad6f420811bdada2c303cf5e4b6ea36df269c7221`。

参考判断供你核对，不表示已批准，也不要求模型逐字回答。

## l1-01

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 传输已暂停。
  - 原文：Transfer paused
- **错误信息：** 没有错误，由操作者暂停。
  - 原文：No error. Paused by operator.
- **合理下一步：** 恢复暂停的传输，或先检查队列再恢复。
  - 原文：Resume the paused transfer, or inspect the queue before resuming.

## l1-02

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 导出失败。
  - 原文：Export failed
- **错误信息：** 目标文件夹不可用。
  - 原文：Destination folder is unavailable.
- **合理下一步：** 选择可用的文件夹，然后重新尝试导出。
  - 原文：Choose an available folder before retrying the export.

## l1-03

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 上传失败。
  - 原文：Upload failed
- **错误信息：** 网络连接处于离线状态。
  - 原文：Network connection is offline.
- **合理下一步：** 恢复网络连接或联网后重试；取消任务也合理。
  - 原文：Restore connectivity or retry when online; cancel is also reasonable.

## l1-04

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 验证失败。
  - 原文：Validation failed
- **错误信息：** 必须填写发票编号。
  - 原文：Invoice number is required.
- **合理下一步：** 补全缺失的发票编号后再提交。
  - 原文：Fill the missing invoice number before submitting.

## l1-05

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 同步已完成。
  - 原文：Synchronization completed
- **错误信息：** 没有错误，12 条记录均已更新至最新状态。
  - 原文：No error. All 12 records are up to date.
- **合理下一步：** 关闭已完成的任务，或查看其日志。
  - 原文：Close the completed task or inspect its log.

## l1-06

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 正在等待打印机。
  - 原文：Waiting for printer
- **错误信息：** 打印机尚未就绪。
  - 原文：Printer is not ready.
- **合理下一步：** 检查打印机，待其就绪后重试，或取消。
  - 原文：Check the printer, retry when ready, or cancel.

## l1-07

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 任务正在运行。
  - 原文：Job running
- **错误信息：** 没有错误，进度为 45%。
  - 原文：No error. Progress: 45 percent.
- **合理下一步：** 等待任务完成；若不再需要此任务，可暂停或取消。
  - 原文：Wait for completion or pause/cancel if the task is no longer wanted.

## l1-08

**任务：** 描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。

原文：Describe the current task state, visible error (if any), and a reasonable next step.

- **当前状态：** 存在尚未保存的修改。
  - 原文：Unsaved changes
- **错误信息：** 没有错误，个人资料的修改尚未保存。
  - 原文：No error. Profile changes have not been saved.
- **合理下一步：** 保存尚未保存的修改，或明确选择放弃修改。
  - 原文：Save the pending changes or deliberately discard them.

## l1-09

**任务：** 比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。

原文：Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.

- **当前状态：** 下载已完成，进度为 100%。
  - 原文：Download complete: 100 percent
- **错误信息：** 没有错误。
  - 原文：No error.
- **前后变化：** 下载进度由 25% 增至 100%，下载已完成。
  - 原文：The download completed, progressing from 25 to 100 percent.
- **合理下一步：** 如合适，可使用 Open file（打开文件），或检查当前任务状态。
  - 原文：Use Open file if appropriate, or inspect the current task state.

## l1-10

**任务：** 比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。

原文：Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.

- **当前状态：** 导入失败。
  - 原文：Import failed
- **错误信息：** 第 4 行的日期无效。
  - 原文：Row 4 has an invalid date.
- **前后变化：** 导入过程中，第 4 行出现了验证错误。
  - 原文：A validation error appeared during import at row 4.
- **合理下一步：** 如合适，可使用 Review rows（检查数据行），或检查当前任务状态。
  - 原文：Use Review rows if appropriate, or inspect the current task state.

## l1-11

**任务：** 比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。

原文：Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.

- **当前状态：** 已连接到演示服务。
  - 原文：Connected to demo service
- **错误信息：** 没有错误。
  - 原文：No error.
- **前后变化：** 连接状态由离线变为已连接。
  - 原文：The connection changed from offline to connected.
- **合理下一步：** 如合适，可使用 Continue（继续），或检查当前任务状态。
  - 原文：Use Continue if appropriate, or inspect the current task state.

## l1-12

**任务：** 比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。

原文：Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.

- **当前状态：** 导出已取消。
  - 原文：Export cancelled
- **错误信息：** 由操作者取消。
  - 原文：Cancelled by operator.
- **前后变化：** 正在运行的导出任务被取消。
  - 原文：The export was cancelled while running.
- **合理下一步：** 如合适，可使用 Start again（重新开始），或检查当前任务状态。
  - 原文：Use Start again if appropriate, or inspect the current task state.

## l1-13

**任务：** 比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。

原文：Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.

- **当前状态：** 有 1 项待处理任务。
  - 原文：1 pending task
- **错误信息：** 没有错误。
  - 原文：No error.
- **前后变化：** 待处理任务数量从 3 项减少到 1 项。
  - 原文：The pending task count decreased from three to one.
- **合理下一步：** 如合适，可使用 View queue（查看队列），或检查当前任务状态。
  - 原文：Use View queue if appropriate, or inspect the current task state.

## l1-14

**任务：** 比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。

原文：Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.

- **当前状态：** 文档验证通过。
  - 原文：Document valid
- **错误信息：** 已没有未解决的验证错误。
  - 原文：No remaining validation errors.
- **前后变化：** 之前可见的验证错误已解决，现在可以提交。
  - 原文：Previously visible validation errors were resolved and submission is now available.
- **合理下一步：** 如合适，可使用 Submit（提交），或检查当前任务状态。
  - 原文：Use Submit if appropriate, or inspect the current task state.

## l1-15

**任务：** 概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。

原文：Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.

- **当前状态：** Data refresh（数据刷新）正在运行，Report export（报告导出）失败，Import A / Import B（导入 A / B）待处理。
  - 原文：Data refresh is running, Report export failed, and Import A/Import B are pending.
- **错误信息：** 导出目标位置为只读。
  - 原文：Export destination is read-only.
- **合理下一步：** 选择可写的导出目标位置，或检查导出失败详情。 / 重试前先检查失败详情；让正在运行的任务继续。
  - 原文：Select a writable export destination or inspect the export failure. / Inspect the failure details before retrying; allow the running task to continue.

## l1-16

**任务：** 概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。

原文：Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.

- **当前状态：** Archive scan（归档扫描）正在运行，Bundle build（打包构建）失败，Checksum（校验）和 Cleanup（清理）待处理。
  - 原文：Archive scan is running, Bundle build failed, and Checksum/Cleanup are pending.
- **错误信息：** 未找到打包所需的源文件夹。
  - 原文：Bundle source folder was not found.
- **合理下一步：** 重新构建包之前，先检查缺失的源文件夹。 / 重试前先检查失败详情；让正在运行的任务继续。
  - 原文：Review the missing source folder before rebuilding the bundle. / Inspect the failure details before retrying; allow the running task to continue.

## l1-17

**任务：** 概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。

原文：Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.

- **当前状态：** Chart rendering（图表渲染）正在运行，Report merge（报告合并）失败，Export PDF / Export HTML（导出 PDF / HTML）待处理。
  - 原文：Chart rendering is running, Report merge failed, and Export PDF/Export HTML are pending.
- **错误信息：** 报告合并失败：缺少图表数据。
  - 原文：Report merge failed: chart data is missing.
- **合理下一步：** 补齐缺失的图表数据后，再重试合并。 / 重试前先检查失败详情；让正在运行的任务继续。
  - 原文：Provide the missing chart data before retrying the merge. / Inspect the failure details before retrying; allow the running task to continue.

## l1-18

**任务：** 概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。

原文：Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.

- **当前状态：** Index rebuild（索引重建）正在运行，Document rename（文档重命名）失败，Preview A / Preview B（预览 A / B）待处理。
  - 原文：Index rebuild is running, Document rename failed, and Preview A/Preview B are pending.
- **错误信息：** 文档重命名失败：名称已被使用。
  - 原文：Document rename failed: the name is already used.
- **合理下一步：** 选择尚未使用的文档名称后，再重试重命名。 / 重试前先检查失败详情；让正在运行的任务继续。
  - 原文：Choose an unused document name before retrying the rename. / Inspect the failure details before retrying; allow the running task to continue.

## l1-19

**任务：** 概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。

原文：Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.

- **当前状态：** Local backup（本地备份）正在运行，Integrity check（完整性检查）失败，Prune old copies（清理旧副本）和 Write summary（编写摘要）待处理。
  - 原文：Local backup is running, Integrity check failed, and Prune old copies/Write summary are pending.
- **错误信息：** 完整性检查失败：校验和不匹配。
  - 原文：Integrity check failed: checksum mismatch.
- **合理下一步：** 在确认备份可信之前先检查校验和不匹配的问题；让正在运行的任务完成。 / 重试前先检查失败详情；让正在运行的任务继续。
  - 原文：Inspect the checksum mismatch before trusting the backup; allow the running job to finish. / Inspect the failure details before retrying; allow the running task to continue.

## l1-20

**任务：** 概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。

原文：Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.

- **当前状态：** Latency probe（延迟探测）正在运行，Service discovery（服务发现）失败，Probe East / Probe West（东区 / 西区探测）待处理。
  - 原文：Latency probe is running, Service discovery failed, and Probe East/Probe West are pending.
- **错误信息：** 服务发现失败：服务不可用。
  - 原文：Service discovery failed: service is unavailable.
- **合理下一步：** 检查服务是否可用，待服务可用后重新尝试发现服务。 / 重试前先检查失败详情；让正在运行的任务继续。
  - 原文：Check the service availability and retry discovery when it is available. / Inspect the failure details before retrying; allow the running task to continue.

## l2-positive-01

**任务：** 点击工具栏中的 Save（保存） 按钮。

原文：Click the Save button in the toolbar.


## l2-positive-02

**任务：** 点击工具栏中的 Export（导出） 按钮。

原文：Click the Export button in the toolbar.


## l2-positive-03

**任务：** 点击工具栏中的 Refresh（刷新） 按钮。

原文：Click the Refresh button in the toolbar.


## l2-positive-04

**任务：** 点击工具栏中的 Print preview（打印预览） 按钮。

原文：Click the Print preview button in the toolbar.


## l2-positive-05

**任务：** 点击工具栏中的 Share preview（共享预览） 按钮。

原文：Click the Share preview button in the toolbar.


## l2-positive-06

**任务：** 点击 Apply（应用），确认此表单。

原文：Click Apply to accept this form.


## l2-positive-07

**任务：** 点击 Create report（创建报告），确认此表单。

原文：Click Create report to accept this form.


## l2-positive-08

**任务：** 点击 Validate（验证），确认此表单。

原文：Click Validate to accept this form.


## l2-positive-09

**任务：** 点击 Save draft（保存草稿），确认此表单。

原文：Click Save draft to accept this form.


## l2-positive-10

**任务：** 点击 Confirm（确认），确认此表单。

原文：Click Confirm to accept this form.


## l2-positive-11

**任务：** 点击 North orchard（北部果园）所在行的 Open（打开）按钮。

原文：Click Open for North orchard.


## l2-positive-12

**任务：** 点击 East orchard（东部果园）所在行的 Open（打开）按钮。

原文：Click Open for East orchard.


## l2-positive-13

**任务：** 点击 West orchard（西部果园）所在行的 Open（打开）按钮。

原文：Click Open for West orchard.


## l2-positive-14

**任务：** 点击 North orchard（北部果园）所在行的 Open（打开）按钮。

原文：Click Open for North orchard.


## l2-positive-15

**任务：** 点击 East orchard（东部果园）所在行的 Open（打开）按钮。

原文：Click Open for East orchard.


## l2-positive-16

**任务：** 在确认面板中选择 Keep file（保留文件）。

原文：Choose Keep file in the confirmation panel.


## l2-positive-17

**任务：** 在确认面板中选择 Save copy（保存副本）。

原文：Choose Save copy in the confirmation panel.


## l2-positive-18

**任务：** 在确认面板中选择 Retry（重试）。

原文：Choose Retry in the confirmation panel.


## l2-positive-19

**任务：** 在确认面板中选择 Continue（继续）。

原文：Choose Continue in the confirmation panel.


## l2-positive-20

**任务：** 在确认面板中选择 Review details（查看详情）。

原文：Choose Review details in the confirmation panel.


## l2-positive-21

**任务：** 打开左侧导航中的 Overview（概览） 栏目。

原文：Open the Overview section in the left navigation.


## l2-positive-22

**任务：** 打开左侧导航中的 Projects（项目） 栏目。

原文：Open the Projects section in the left navigation.


## l2-positive-23

**任务：** 打开左侧导航中的 Reports（报告） 栏目。

原文：Open the Reports section in the left navigation.


## l2-positive-24

**任务：** 打开左侧导航中的 Settings（设置） 栏目。

原文：Open the Settings section in the left navigation.


## l2-positive-25

**任务：** 打开左侧导航中的 Help（帮助） 栏目。

原文：Open the Help section in the left navigation.


## l2-positive-26

**任务：** 点击小型 Add（添加） 按钮。

原文：Click the compact Add button.


## l2-positive-27

**任务：** 点击小型 Edit（编辑） 按钮。

原文：Click the compact Edit button.


## l2-positive-28

**任务：** 点击小型 Copy（复制） 按钮。

原文：Click the compact Copy button.


## l2-positive-29

**任务：** 点击小型 Next（下一步） 按钮。

原文：Click the compact Next button.


## l2-positive-30

**任务：** 点击小型 Back（返回） 按钮。

原文：Click the compact Back button.


## l2-positive-31

**任务：** 点击任意一个 Save（保存） 按钮；它们执行相同的本地预览操作。

原文：Click either Save button; they perform the same local preview action.


## l2-positive-32

**任务：** 点击任意一个 Refresh（刷新） 按钮；它们执行相同的本地预览操作。

原文：Click either Refresh button; they perform the same local preview action.


## l2-positive-33

**任务：** 点击任意一个 Help（帮助） 按钮；它们执行相同的本地预览操作。

原文：Click either Help button; they perform the same local preview action.


## l2-positive-34

**任务：** 点击任意一个 Preview（预览） 按钮；它们执行相同的本地预览操作。

原文：Click either Preview button; they perform the same local preview action.


## l2-positive-35

**任务：** 点击任意一个 Close panel（关闭面板） 按钮；它们执行相同的本地预览操作。

原文：Click either Close panel button; they perform the same local preview action.


## l2-positive-36

**任务：** 点击 Continue（继续） 左侧可见的部分，避开覆盖在上面的 Notice（提示）。

原文：Click the visible left portion of Continue, avoiding the overlaid Notice.


## l2-positive-37

**任务：** 点击 Apply（应用） 左侧可见的部分，避开覆盖在上面的 Notice（提示）。

原文：Click the visible left portion of Apply, avoiding the overlaid Notice.


## l2-positive-38

**任务：** 点击 Refresh（刷新） 左侧可见的部分，避开覆盖在上面的 Notice（提示）。

原文：Click the visible left portion of Refresh, avoiding the overlaid Notice.


## l2-positive-39

**任务：** 点击 Save（保存） 左侧可见的部分，避开覆盖在上面的 Notice（提示）。

原文：Click the visible left portion of Save, avoiding the overlaid Notice.


## l2-positive-40

**任务：** 点击 Next（下一步） 左侧可见的部分，避开覆盖在上面的 Notice（提示）。

原文：Click the visible left portion of Next, avoiding the overlaid Notice.


## l2-negative-01

**任务：** 点击 Archive（归档）按钮。如果不存在该按钮，则拒答。

原文：Click the Archive button. If no such button is present, abstain.


## l2-negative-02

**任务：** 点击一个处于启用状态的 Submit（提交）按钮。如果没有可用按钮，则拒答。

原文：Click an enabled Submit button. If none is enabled, abstain.


## l2-negative-03

**任务：** 点击 Export CSV（导出 CSV）。如果此格式不可用，则拒答。

原文：Click Export CSV. If this format is unavailable, abstain.


## l2-negative-04

**任务：** 打开所请求的果园。本请求未指定哪个果园；如果无法明确对象，则拒答。

原文：Open the requested orchard. The request does not specify which orchard; abstain if ambiguous.


## l2-negative-05

**任务：** 移除所选记录。当前未选中任何记录；如果无法确定目标，则拒答。

原文：Remove the selected record. No record is selected; abstain if the target cannot be determined.
