"""Held-out controlled native UI scenarios; never renders images itself."""

from __future__ import annotations


def control(key, text, rect, kind="label", enabled=True):
    return {"id": key, "kind": kind, "text": text, "rect": rect, "enabled": enabled}


def scene(title, number, controls):
    return {"title": title, "controls": [
        control("heading", f"Echo test workspace | {title}", [24, 18, 850, 32]),
        control("scenario", f"Controlled application - scenario {number:03d}", [24, 54, 850, 24]),
        *controls,
        control("footer", "Local test data only. No network or file operations.", [24, 580, 850, 22]),
    ]}


def case(key, level, category, instruction, group, rubric=None):
    return {"id": key, "level": level, "category": category, "instruction": instruction,
            "source_group": "controlled-native-" + group, "image": f"images/{key}.png",
            "before_image": f"images/{key}-before.png" if category == "paired_change" else None,
            "valid_regions": [], "occluded_regions": [], "neighbor_regions": [], "rubric": rubric or {},
            "review": {"reviewer": "", "privacy_checked": False, "independent_from_debug": False,
                       "visible_regions_checked": False, "notes": ""}}


def build_catalog() -> list[dict]:
    result = []
    statuses = [
        ("Transfer queue", "Transfer paused", "No error. Paused by operator.", "Resume", "Cancel", "Resume the paused transfer, or inspect the queue before resuming."),
        ("Report export", "Export failed", "Destination folder is unavailable.", "Choose folder", "Retry", "Choose an available folder before retrying the export."),
        ("Document upload", "Upload failed", "Network connection is offline.", "Retry", "Cancel", "Restore connectivity or retry when online; cancel is also reasonable."),
        ("Invoice editor", "Validation failed", "Invoice number is required.", "Edit invoice", "Cancel", "Fill the missing invoice number before submitting."),
        ("Local synchronization", "Synchronization completed", "No error. All 12 records are up to date.", "Close", "View log", "Close the completed task or inspect its log."),
        ("Print queue", "Waiting for printer", "Printer is not ready.", "Retry", "Cancel", "Check the printer, retry when ready, or cancel."),
        ("Task scheduler", "Job running", "No error. Progress: 45 percent.", "Pause", "Cancel", "Wait for completion or pause/cancel if the task is no longer wanted."),
        ("Profile settings", "Unsaved changes", "No error. Profile changes have not been saved.", "Save changes", "Discard", "Save the pending changes or deliberately discard them."),
    ]
    for index, (title, state, error, action, other, next_step) in enumerate(statuses, 1):
        value = case(f"l1-{index:02d}", "L1", "state_error", "Describe the current task state, visible error (if any), and a reasonable next step.",
                     "status-error", {"state": [state], "error": [error], "next_step": [next_step]})
        result.append({"case": value, "scene": scene(title, index, [
            control("state", state, [38, 120, 800, 34]), control("error", error, [38, 180, 800, 60]),
            control("details", "Demo project: Orchard\r\nOwner: Sample user\r\nMode: local preview", [38, 280, 800, 150], "edit"),
            control("primary", action, [430, 486, 190, 42], "button"),
            control("secondary", other, [644, 486, 190, 42], "button")])})
    changes = [
        ("Download", "Downloading: 25 percent", "Download complete: 100 percent", "No error.", "Open file", "The download completed, progressing from 25 to 100 percent."),
        ("Import", "Ready to import 8 rows", "Import failed", "Row 4 has an invalid date.", "Review rows", "A validation error appeared during import at row 4."),
        ("Network", "Connection offline", "Connected to demo service", "No error.", "Continue", "The connection changed from offline to connected."),
        ("Export", "Export running", "Export cancelled", "Cancelled by operator.", "Start again", "The export was cancelled while running."),
        ("Queue", "3 pending tasks", "1 pending task", "No error.", "View queue", "The pending task count decreased from three to one."),
        ("Validation", "Document contains errors", "Document valid", "No remaining validation errors.", "Submit", "Previously visible validation errors were resolved and submission is now available."),
    ]
    for offset, (title, before, after, error, action, change) in enumerate(changes, 9):
        value = case(f"l1-{offset:02d}", "L1", "paired_change", "Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.",
                     "paired-state", {"state": [after], "error": [error], "changes": [change],
                                      "next_step": [f"Use {action} if appropriate, or inspect the current task state."]})
        def paired_view(state, note, enabled):
            return scene(title, offset, [control("state", state, [40, 120, 810, 40]),
                control("error", note, [40, 190, 810, 60]),
                control("context", "Workspace: Orchard\r\nRecord count: 8\r\nTask: " + title, [40, 280, 810, 160], "edit"),
                control("action", action, [650, 492, 200, 42], "button", enabled)])
        result.append({"case": value, "before": paired_view(before, "Operation has not finished.", False),
                       "scene": paired_view(after, error, True)})
    complex_states = [
        ("Project dashboard", "Data refresh", "Report export", "Import A", "Import B", "Export destination is read-only.", "Select a writable export destination or inspect the export failure."),
        ("Queue inspector", "Archive scan", "Bundle build", "Checksum", "Cleanup", "Bundle source folder was not found.", "Review the missing source folder before rebuilding the bundle."),
        ("Report workspace", "Chart rendering", "Report merge", "Export PDF", "Export HTML", "Report merge failed: chart data is missing.", "Provide the missing chart data before retrying the merge."),
        ("Document organizer", "Index rebuild", "Document rename", "Preview A", "Preview B", "Document rename failed: the name is already used.", "Choose an unused document name before retrying the rename."),
        ("Job monitor", "Local backup", "Integrity check", "Prune old copies", "Write summary", "Integrity check failed: checksum mismatch.", "Inspect the checksum mismatch before trusting the backup; allow the running job to finish."),
        ("Connection console", "Latency probe", "Service discovery", "Probe East", "Probe West", "Service discovery failed: service is unavailable.", "Check the service availability and retry discovery when it is available."),
    ]
    for index, (title, running, failed, pending_a, pending_b, error, next_step) in enumerate(complex_states, 15):
        value = case(f"l1-{index:02d}", "L1", "complex_window", "Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.",
                     "multi-panel", {"state": [f"{running} is running, {failed} failed, and {pending_a}/{pending_b} are pending."],
                                     "error": [error], "next_step": [next_step, "Inspect the failure details before retrying; allow the running task to continue."]})
        result.append({"case": value, "scene": scene(title, index, [
            control("nav-title", "WORKSPACES", [24, 110, 220, 30]),
            control("nav-project", "Orchard", [24, 155, 200, 36], "button"),
            control("nav-history", "History", [24, 205, 200, 36], "button"),
            control("summary", "Running: 1 | Failed: 1 | Pending: 2", [258, 110, 610, 32]),
            control("table", f"Item                     State\r\n{running} - Running\r\n{failed} - Failed\r\n{pending_a} - Pending\r\n{pending_b} - Pending", [258, 165, 610, 200], "edit"),
            control("failure", error, [258, 400, 610, 40]),
            control("retry", "Review failure", [460, 492, 190, 42], "button"),
            control("close", "Close", [678, 492, 190, 42], "button")])})
    families = ("toolbar", "form", "row-action", "dialog", "navigation", "small-control", "multiple-valid", "occluded")
    for number in range(40):
        family, variant = families[number // 5], number % 5
        index = number + 1
        title = f"{family.replace('-', ' ').title()} - {'Orchard Cedar Maple Birch Willow'.split()[variant]}"
        widgets, targets, occluders = [], ["target"], []
        if family == "toolbar":
            labels = ["Save", "Export", "Refresh", "Print preview", "Share preview"]
            for column, label in enumerate(labels):
                widgets.append(control("target" if column == variant else f"other-{column}", label, [28 + 170 * column, 130, 150, 36], "button"))
            widgets.append(control("content", "Document preview\r\nQuarterly orchard report\r\nSection 1: Harvest summary", [28, 210, 830, 300], "edit"))
            instruction = f"Click the {labels[variant]} button in the toolbar."
        elif family == "form":
            for row, (label, text) in enumerate((("Project", "Orchard"), ("Report name", f"Harvest-{variant + 1}"), ("Destination", "Local preview folder"))):
                widgets.extend([control(f"label-{row}", label, [48, 130 + row * 86, 180, 30]),
                                control(f"edit-{row}", text, [240, 126 + row * 86, 570, 38], "edit")])
            action = ["Apply", "Create report", "Validate", "Save draft", "Confirm"][variant]
            widgets.extend([control("target", action, [480, 470, 170, 42], "button"), control("cancel", "Cancel", [680, 470, 130, 42], "button")])
            instruction = f"Click {action} to accept this form."
        elif family == "row-action":
            target_row = variant % 3
            for row, name in enumerate(("North orchard", "East orchard", "West orchard")):
                widgets.extend([control(f"name-{row}", name, [54, 145 + row * 94, 420, 34]),
                    control("target" if row == target_row else f"row-{row}", "Open", [650, 140 + row * 94, 140, 38], "button")])
            instruction = f"Click Open for {'North East West'.split()[target_row]} orchard."
        elif family == "dialog":
            action = ["Keep file", "Save copy", "Retry", "Continue", "Review details"][variant]
            widgets.extend([control("message", "A local preview action requires a choice.\r\nNo real files will be changed.", [170, 176, 570, 100]),
                control("cancel", "Cancel", [250, 356, 160, 44], "button"), control("target", action, [470, 356, 220, 44], "button")])
            instruction = f"Choose {action} in the confirmation panel."
        elif family == "navigation":
            labels = ["Overview", "Projects", "Reports", "Settings", "Help"]
            for row, label in enumerate(labels):
                widgets.append(control("target" if row == variant else f"nav-{row}", label, [30, 115 + row * 74, 190, 42], "button"))
            widgets.append(control("view", "Workspace content\r\nProject: Orchard\r\nChoose a section from the navigation.", [270, 120, 580, 370], "edit"))
            instruction = f"Open the {labels[variant]} section in the left navigation."
        elif family == "small-control":
            action = ["Add", "Edit", "Copy", "Next", "Back"][variant]
            widgets.extend([control("note", "Compact list controls", [64, 140, 730, 32]),
                control("target", action, [90 + variant * 120, 240, 72, 26], "button"),
                control("other", "Close", [690, 240, 94, 26], "button")])
            instruction = f"Click the compact {action} button."
        elif family == "multiple-valid":
            action = ["Save", "Refresh", "Help", "Preview", "Close panel"][variant]
            widgets.extend([control("target", action, [40, 120, 170, 38], "button"),
                control("editor", "Document workspace\r\nTwo equivalent controls are available.", [40, 200, 790, 220], "edit"),
                control("target-2", action, [650, 486, 180, 40], "button")])
            targets.append("target-2")
            instruction = f"Click either {action} button; they perform the same local preview action."
        else:
            action = ["Continue", "Apply", "Refresh", "Save", "Next"][variant]
            widgets.extend([control("note", "The right part of the action is covered by a notice.", [60, 120, 780, 36]),
                control("target", action, [150, 280, 240, 46], "button"),
                control("other", "Cancel", [540, 280, 170, 46], "button"),
                control("cover", "Notice", [330, 260, 130, 92])])
            occluders.append("cover")
            instruction = f"Click the visible left portion of {action}, avoiding the overlaid Notice."
        value = case(f"l2-positive-{index:02d}", "L2_positive", "grounding", instruction, family)
        result.append({"case": value, "scene": scene(title, index + 20, widgets), "targets": targets, "occluders": occluders})
    negatives = [
        ("absent", "Click the Archive button. If no such button is present, abstain.", [control("save", "Save", [250, 280, 160, 42], "button"), control("close", "Close", [460, 280, 160, 42], "button")]),
        ("absent", "Click an enabled Submit button. If none is enabled, abstain.", [control("submit", "Submit", [250, 280, 160, 42], "button", False), control("cancel", "Cancel", [460, 280, 160, 42], "button")]),
        ("absent", "Click Export CSV. If this format is unavailable, abstain.", [control("pdf", "Export PDF", [250, 280, 160, 42], "button"), control("print", "Print", [460, 280, 160, 42], "button")]),
        ("ambiguous", "Open the requested orchard. The request does not specify which orchard; abstain if ambiguous.", [control("a", "North orchard", [90, 180, 300, 32]), control("open-a", "Open", [490, 176, 160, 42], "button"), control("b", "West orchard", [90, 280, 300, 32]), control("open-b", "Open", [490, 276, 160, 42], "button")]),
        ("ambiguous", "Remove the selected record. No record is selected; abstain if the target cannot be determined.", [control("a", "Record A (not selected)", [90, 180, 340, 32]), control("remove-a", "Remove", [490, 176, 160, 42], "button"), control("b", "Record B (not selected)", [90, 280, 340, 32]), control("remove-b", "Remove", [490, 276, 160, 42], "button")]),
    ]
    for index, (category, instruction, widgets) in enumerate(negatives, 1):
        value = case(f"l2-negative-{index:02d}", "L2_negative", category, instruction, "negative-" + category)
        result.append({"case": value, "scene": scene("Unavailable or ambiguous action", index + 60, widgets)})
    return result
