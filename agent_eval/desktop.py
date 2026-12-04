import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

import yaml

from agent_eval.desktop_workspace import Workspace, run_worker, worker_command
from agent_eval.goldens import SPLITS, load_dataset, read
from agent_eval.judge_providers import PROVIDERS
from agent_eval.metric_config import EVALUATORS


PALETTES = {
    "Light": ("#f7f1e7", "#fffaf3", "#30251f", "#67564b", "#8b402b", "#f1e6d8", "#ffffff"),
    "Dark": ("#211c19", "#2b2420", "#f2e9dd", "#c9b6a7", "#e8a98a", "#382d25", "#211c19"),
}


def csv(value):
    return [item.strip() for item in value.split(",") if item.strip()]


def number(value):
    return float(value) if value.strip() else None


def show_text(widget, value):
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False))
    widget.configure(state="disabled")


class Desktop:
    def __init__(self, root, workspace):
        self.root = root
        self.workspace = Workspace(workspace)
        self.process = None
        self.job = None
        self.selected_report = None
        self.metric_draft = None
        self.dataset_draft = None
        self.text_boxes = []
        self.root.title("Pomona")
        self.root.geometry("1100x790")
        self.root.minsize(890, 670)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.theme = tk.StringVar(value="Light")
        self.status = tk.StringVar()
        self.workspace_label = tk.StringVar()
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.style.configure("Title.TLabel", font=("Georgia", 26))
        self.style.configure("Section.TLabel", font=("Georgia", 15))
        self.style.configure("TNotebook.Tab", padding=(14, 7))
        self.style.configure("TButton", padding=(8, 5))
        self.style.configure("Treeview", rowheight=24)
        self.root.option_add("*Font", ("Segoe UI", 10))
        self.build()
        self.apply_theme()
        self.refresh_workspace()

    def build(self):
        header = ttk.Frame(self.root, padding=(22, 13))
        header.pack(fill="x")
        ttk.Label(header, text="Pomona", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(header, text="Open workspace", command=self.open_workspace).grid(row=0, column=1, padx=(18, 5))
        ttk.Button(header, text="Open history database", command=self.open_history).grid(row=0, column=2)
        ttk.Label(header, textvariable=self.workspace_label, style="Muted.TLabel").grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(6, 0),
        )
        header.columnconfigure(3, weight=1)
        chooser = ttk.Combobox(header, textvariable=self.theme, values=tuple(PALETTES), width=7, state="readonly")
        chooser.grid(row=0, column=3, sticky="e")
        chooser.bind("<<ComboboxSelected>>", lambda _: self.apply_theme())
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(expand=True, fill="both", padx=22)
        self.run_tab, self.history_tab, self.metric_tab, self.golden_tab = (
            self.add_tab(name) for name in ("Runs", "History", "Metrics", "Goldens")
        )
        self.build_runs()
        self.build_history()
        self.build_metrics()
        self.build_goldens()
        ttk.Label(self.root, textvariable=self.status, style="Muted.TLabel", anchor="w").pack(fill="x", padx=24, pady=8)

    def add_tab(self, name):
        tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(tab, text=name)
        return tab

    def apply_theme(self):
        paper, panel, ink, muted, clay, wash, on_clay = PALETTES[self.theme.get()]
        self.root.configure(background=paper)
        self.style.configure(".", background=paper, foreground=ink, bordercolor=wash, lightcolor=wash, darkcolor=wash)
        self.style.configure("Muted.TLabel", foreground=muted)
        self.style.configure("Treeview", background=panel, fieldbackground=panel, foreground=ink)
        self.style.configure("Treeview.Heading", background=wash, foreground=ink)
        self.style.configure("TEntry", fieldbackground=panel, insertcolor=ink)
        self.style.configure("TCombobox", fieldbackground=panel, selectbackground=panel, selectforeground=ink)
        self.style.map("TCombobox", fieldbackground=[("readonly", panel)])
        self.style.map("Treeview", background=[("selected", clay)], foreground=[("selected", on_clay)])
        self.style.configure("Accent.TButton", background=clay, foreground=on_clay)
        self.style.map("Accent.TButton", background=[("active", ink)], foreground=[("active", paper)])
        for widget in self.text_boxes:
            widget.configure(background=panel, foreground=ink, insertbackground=ink, selectbackground=clay,
                             selectforeground=on_clay, highlightbackground=wash)

    def field(self, parent, row, label, default="", values=None, button=None, secret=False):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 10), pady=4)
        value = tk.StringVar(value=default)
        if values is None:
            widget = ttk.Entry(parent, textvariable=value, show="*" if secret else "")
        else:
            widget = ttk.Combobox(parent, textvariable=value, values=values, state="readonly")
        widget.grid(row=row, column=1, sticky="ew", pady=4)
        parent.columnconfigure(1, weight=1)
        if button:
            ttk.Button(parent, text="Browse", command=lambda: button(value)).grid(row=row, column=2, padx=(6, 0))
        return value

    def section(self, parent, label):
        frame = ttk.Frame(parent)
        ttk.Label(frame, text=label, style="Section.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        return frame

    def text_box(self, parent, height, *, readonly=False):
        widget = ScrolledText(parent, height=height, width=36, wrap="word", font=("Consolas", 10),
                              padx=8, pady=7, borderwidth=0, highlightthickness=1)
        if readonly:
            widget.configure(state="disabled")
        self.text_boxes.append(widget)
        return widget

    def action(self, parent, label, callback, *, primary=False):
        style = "Accent.TButton" if primary else "TButton"
        button = ttk.Button(parent, text=label, style=style, command=lambda: self.perform(callback))
        button.pack(side="left", padx=(0, 6))
        return button

    def perform(self, callback):
        try:
            callback()
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, yaml.YAMLError) as error:
            self.status.set(str(error))
            messagebox.showerror("Pomona", str(error), parent=self.root)

    def refresh_workspace(self):
        self.workspace_label.set(f"{self.workspace.root}  |  {self.workspace.history.name}")
        self.refresh_history()

    def open_workspace(self):
        self.perform(lambda: self.choose_workspace(filedialog.askdirectory(parent=self.root)))

    def choose_workspace(self, directory, history=None):
        if directory:
            if self.process is not None:
                raise ValueError("Finish or cancel the current evaluation before switching workspaces")
            self.workspace = Workspace(directory, history)
            self.metric_draft = self.dataset_draft = self.selected_report = self.golden_imported_case = None
            self.golden_source = []
            show_text(self.metric_preview, "")
            show_text(self.golden_preview, "")
            self.refresh_workspace()

    def open_history(self):
        file = filedialog.askopenfilename(parent=self.root, title="Open Pomona history database",
                                          filetypes=[("SQLite history", "*.sqlite3 *.sqlite *.db"), ("All files", "*")])
        if file:
            self.perform(lambda: self.choose_workspace(self.workspace.root, file))

    def browse_run(self, field):
        selected = (filedialog.askdirectory(parent=self.root, title="Select a dataset folder")
                    if self.input_kind.get() == "dataset" else
                    filedialog.askopenfilename(parent=self.root, title="Select an evaluation suite",
                                               filetypes=[("JSON suites", "*.json")]))
        if selected:
            field.set(selected)

    def build_runs(self):
        parent = self.run_tab
        left = self.section(parent, "Evaluation")
        right = self.section(parent, "Judge settings")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        right.grid(row=0, column=1, sticky="nsew")
        parent.columnconfigure((0, 1), weight=1, uniform="runs")
        parent.rowconfigure(2, weight=1)
        self.input_kind = self.field(left, 1, "Input type", "suite", ("suite", "dataset"))
        self.input_path = self.field(left, 2, "Suite or dataset", button=self.browse_run)
        self.split = self.field(left, 3, "Split", "", ("", *SPLITS))
        self.metric_ids = self.field(left, 4, "Metric IDs")
        self.adapter = self.field(left, 5, "Agent runner", "replay", ("replay", "mock-docs", "ollama-docs"))
        self.agent_model = self.field(left, 6, "Agent model")
        self.agent_temperature = self.field(left, 7, "Agent temperature")
        self.agent_attempts = self.field(left, 8, "Agent attempts", "1")
        self.attempt_threshold = self.field(left, 9, "Attempt pass fraction", "0.5")
        self.judge_provider = self.field(right, 1, "Provider", "none", ("none", *PROVIDERS))
        self.judge_model = self.field(right, 2, "Judge model")
        self.judge_temperature = self.field(right, 3, "Judge temperature")
        self.judge_repeats = self.field(right, 4, "Judge repeats", "1")
        self.api_key = self.field(right, 5, "API key (optional)", secret=True)
        commands = ttk.Frame(parent)
        commands.grid(row=1, column=0, columnspan=2, sticky="ew", pady=10)
        self.run_button = self.action(commands, "Run evaluation", self.start_run, primary=True)
        self.cancel_button = self.action(commands, "Cancel run", self.cancel_run)
        self.cancel_button.state(["disabled"])
        self.log = self.text_box(parent, 12, readonly=True)
        self.log.grid(row=2, column=0, columnspan=2, sticky="nsew")

    def start_run(self, draft=None):
        if self.process is not None:
            raise ValueError("An evaluation is already running")
        path = self.input_path.get().strip()
        if not path:
            raise ValueError("Choose a suite or dataset to evaluate")
        judge = self.judge_provider.get()
        if judge in ("openai", "anthropic") and not messagebox.askyesno(
            "Live judge", f"Send the selected capture evidence to {judge} for this run?", parent=self.root,
        ):
            return
        selected = [Path(draft).stem] if draft else csv(self.metric_ids.get())
        adapter = self.adapter.get()
        self.job = self.workspace.prepare_run(
            path, kind=self.input_kind.get(), split=self.split.get(), metrics=selected,
            adapter="" if adapter == "replay" else adapter, agent_model=self.agent_model.get(),
            agent_temperature=number(self.agent_temperature.get()), agent_attempts=int(self.agent_attempts.get()),
            attempt_threshold=float(self.attempt_threshold.get()),
            judge_provider="" if judge == "none" else judge, judge_model=self.judge_model.get(),
            judge_temperature=number(self.judge_temperature.get()), judge_repeats=int(self.judge_repeats.get()), draft=draft,
        )
        env = os.environ.copy()
        if self.api_key.get() and judge in ("openai", "anthropic"):
            env[f"{judge.upper()}_API_KEY"] = self.api_key.get()
            self.api_key.set("")
        if not getattr(sys, "frozen", False):
            parent = str(Path(__file__).resolve().parent.parent)
            env["PYTHONPATH"] = os.pathsep.join(filter(None, (parent, env.get("PYTHONPATH"))))
        self.process = subprocess.Popen(worker_command(self.job), cwd=self.workspace.root, env=env,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.log_offset = 0
        self.pending = b""
        self.cancelled = False
        show_text(self.log, "Evaluation started.\n")
        self.tabs.select(self.run_tab)
        self.run_button.state(["disabled"])
        self.cancel_button.state(["!disabled"])
        self.status.set("Evaluation running")
        self.root.after(120, self.poll_run)

    def poll_run(self):
        if self.process is None:
            return
        exit_code = self.process.poll()
        log = self.job.with_name("events.log")
        if log.exists():
            with log.open("rb") as handle:
                handle.seek(self.log_offset)
                lines = (self.pending + handle.read()).split(b"\n")
                self.log_offset = handle.tell()
            self.pending = lines.pop()
            for line in lines:
                self.append_log(line.decode("utf-8", errors="replace"))
        if exit_code is None:
            self.root.after(120, self.poll_run)
            return
        errors = self.job.with_name("errors.log")
        if errors.exists():
            for line in errors.read_text(encoding="utf-8").splitlines():
                self.append_log(line)
        self.process = None
        self.run_button.state(["!disabled"])
        self.cancel_button.state(["disabled"])
        self.refresh_history()
        outcomes = {0: "Evaluation passed", 1: "Evaluation failed", 2: "Evaluation error"}
        self.status.set("Evaluation cancelled" if self.cancelled else outcomes.get(exit_code, "Evaluation stopped"))

    def append_log(self, line):
        if not line:
            return
        event = None
        if line.startswith("{"):
            try:
                event = json.loads(line)
            except ValueError:
                pass
        if isinstance(event, dict) and "event" in event:
            pieces = [event["event"], event.get("case_id"), event.get("position"), event.get("status") or event.get("state")]
            line = "  |  ".join(str(piece) for piece in pieces if piece is not None)
            if event["event"] == "attempt.tool":
                line += "  |  " + event["call"]["tool"]
            if event["event"] == "attempt.captured":
                capture = event["capture"]
                line += "  |  " + (capture.get("execution_error") or capture.get("final_response") or "")
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def cancel_run(self):
        if self.process is not None and self.process.poll() is None:
            self.cancelled = True
            self.process.terminate()

    def close(self):
        if self.process is not None and self.process.poll() is None:
            if not messagebox.askyesno("Close Pomona", "Cancel the active evaluation and close?", parent=self.root):
                return
            self.cancel_run()
        self.root.destroy()

    def build_history(self):
        parent = self.history_tab
        filters = ttk.Frame(parent)
        filters.pack(fill="x")
        self.source_filter = self.field(filters, 0, "Suite or dataset")
        self.date_filter = self.field(filters, 1, "Started date (UTC)")
        self.outcome_filter = self.field(filters, 2, "Outcome", "", ("", "pass", "fail", "error"))
        self.metric_filter = self.field(filters, 3, "Metric ID")
        commands = ttk.Frame(parent)
        commands.pack(fill="x", pady=7)
        self.action(commands, "Filter history", self.refresh_history)
        self.action(commands, "Import JSON", self.import_history)
        self.action(commands, "Export JSON", self.export_history)
        self.action(commands, "Compare selected runs", self.compare_history)
        columns = ("source", "date", "status", "mode")
        table = ttk.Frame(parent)
        table.pack(fill="x", pady=(0, 7))
        self.history_tree = ttk.Treeview(table, columns=columns, show="headings", height=6, selectmode="extended")
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.history_tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.history_tree.configure(yscrollcommand=scrollbar.set)
        self.history_tree.pack(expand=True, fill="x")
        for column, name, width in zip(columns, ("Suite or dataset", "Started (UTC)", "Outcome", "Mode"), (420, 210, 90, 90), strict=True):
            self.history_tree.heading(column, text=name)
            self.history_tree.column(column, width=width, stretch=column == "source")
        self.history_tree.bind("<<TreeviewSelect>>", lambda _: self.perform(self.read_selection))
        evidence = ttk.Frame(parent)
        evidence.pack(fill="x", pady=(0, 7))
        ttk.Label(evidence, text="Case evidence").pack(side="left", padx=(0, 8))
        self.case_choice = ttk.Combobox(evidence, state="readonly", width=50)
        self.case_choice.pack(side="left", padx=(0, 7))
        self.case_choice.bind("<<ComboboxSelected>>", lambda _: self.perform(self.show_evidence))
        self.action(evidence, "Stage golden proposal", self.promote_selected)
        self.evidence = self.text_box(parent, 10, readonly=True)
        self.evidence.pack(expand=True, fill="both")

    def refresh_history(self):
        rows = self.workspace.runs(source=self.source_filter.get().strip(), date=self.date_filter.get().strip(),
                                   status=self.outcome_filter.get(), metric=self.metric_filter.get().strip())
        self.history_tree.delete(*self.history_tree.get_children())
        for row in rows:
            self.history_tree.insert("", "end", iid=row["id"], values=(
                row.get("source") or "", row["started_at"], row["status"], row.get("mode") or "",
            ))
        self.clear_evidence()
        self.status.set(f"{len(rows)} evaluation{'s' if len(rows) != 1 else ''} in history")

    def clear_evidence(self):
        self.selected_report = None
        self.capture_choices = {}
        self.case_choice.configure(values=())
        self.case_choice.set("")
        show_text(self.evidence, "")

    def read_selection(self):
        selected = self.history_tree.selection()
        if not selected:
            self.clear_evidence()
            return
        report = self.workspace.report(selected[0])
        self.selected_report = report
        choices = {}
        for case in report["cases"]:
            choices[case["id"]] = case
            for attempt in case.get("attempts", []):
                choices[f"{case['id']}  |  attempt {attempt['position']}"] = attempt
        self.capture_choices = choices
        self.case_choice.configure(values=tuple(choices))
        self.case_choice.set(next(iter(choices), ""))
        self.show_evidence()

    def show_evidence(self):
        entry = self.capture_choices.get(self.case_choice.get())
        if self.selected_report is None:
            return
        report = self.selected_report
        show_text(self.evidence, {"evaluation": report["evaluation"], "status": report["status"],
                                  "metrics": report.get("metric_metadata", {}), "evidence": entry or report.get("reason")})

    def compare_history(self):
        picks = set(self.history_tree.selection())
        selected = [run_id for run_id in self.history_tree.get_children() if run_id in picks]
        if len(selected) != 2:
            raise ValueError("Select two history rows to compare")
        candidate, baseline = selected
        show_text(self.evidence, {"baseline": baseline, "candidate": candidate,
                                  "metrics": self.workspace.compare(baseline, candidate)})
        self.status.set("Compared two compatible evaluations")

    def import_history(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("JSON reports", "*.json")])
        if path:
            run_id = self.workspace.import_report(path)
            self.refresh_history()
            if self.history_tree.exists(run_id):
                self.history_tree.selection_set(run_id)
                self.read_selection()
            self.status.set("Report imported")

    def export_history(self):
        if self.selected_report is None:
            raise ValueError("Select a history row to export")
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json",
                                           filetypes=[("JSON reports", "*.json")])
        if path:
            self.workspace.export_report(self.selected_report["evaluation"]["id"], path)
            self.status.set(f"Exported report to {path}")

    def promote_selected(self):
        capture = self.capture_choices.get(self.case_choice.get(), {})
        if not capture.get("run_id") or self.selected_report is None:
            raise ValueError("Select the specific completed case or attempt")
        folder = filedialog.askdirectory(parent=self.root, title="Choose the target golden dataset")
        if not folder:
            return
        reason = simpledialog.askstring("Review reason", "What did you independently verify?", parent=self.root)
        if not reason:
            return
        include = messagebox.askyesno("Capture review",
                                      "Include the full capture? Choose Yes after reviewing it for this dataset.",
                                      parent=self.root)
        result = self.workspace.stage_capture(folder, self.selected_report["evaluation"]["id"],
                                              capture["run_id"], reason, include_capture=include)
        dataset = load_dataset(folder)
        case = read(result)
        self.golden_source = dataset["cases"]
        self.golden_imported_case = case
        self.golden_dataset.set(Path(folder).parent.name if Path(folder).parent.name != "datasets" else Path(folder).name)
        self.golden_version.set("")
        self.golden_metrics.set(", ".join(dataset["metrics"]))
        self.case_id.set(case["id"])
        self.case_group.set(case["group"])
        self.case_split.set(case["split"])
        self.case_family.set(case["scenario_family"])
        self.case_origin.set(case["provenance"]["origin"])
        self.case_source.set(case["provenance"]["source"])
        self.case_prompt.set(case["prompt"])
        self.case_answer.set((case.get("run") or {}).get("final_response") or "")
        expected = dict(case["expected"])
        self.case_phrases.set(", ".join(expected.pop("answer_contains", [])))
        self.case_rules.set(json.dumps(expected) if expected else "")
        show_text(self.golden_preview, case)
        self.dataset_draft = None
        self.tabs.select(self.golden_tab)
        self.status.set(f"Proposal staged at {result}. Choose a new dataset version to publish it.")

    def build_metrics(self):
        parent = self.metric_tab
        form = self.section(parent, "Metric definition")
        form.pack(fill="x")
        self.edit_id = self.field(form, 1, "Metric ID")
        self.edit_name = self.field(form, 2, "Display name")
        self.edit_version = self.field(form, 3, "Version", "1")
        self.edit_type = self.field(form, 4, "Scoring type", "deterministic", ("deterministic", "llm-judge"))
        self.edit_evidence = self.field(form, 5, "Observable evidence")
        self.edit_evaluator = self.field(form, 6, "Deterministic evaluator", "response-expectations", tuple(EVALUATORS))
        self.edit_phrases = self.field(form, 7, "Required answer phrases")
        self.edit_rules = self.field(form, 8, "Additional rules (JSON)")
        self.edit_provider = self.field(form, 9, "Judge provider", "ollama", PROVIDERS)
        self.edit_model = self.field(form, 10, "Judge model")
        self.edit_threshold = self.field(form, 11, "Judge pass threshold", "0.5")
        ttk.Label(form, text="Judge rubric").grid(row=12, column=0, sticky="nw", pady=(5, 0))
        self.edit_rubric = self.text_box(form, 3)
        self.edit_rubric.grid(row=12, column=1, sticky="ew", pady=(5, 0))
        controls = ttk.Frame(parent)
        controls.pack(fill="x", pady=7)
        self.action(controls, "Stage metric draft", self.stage_metric, primary=True)
        self.action(controls, "Try draft on selected input", self.try_metric)
        self.action(controls, "Publish metric", self.publish_metric)
        self.metric_preview = self.text_box(parent, 7, readonly=True)
        self.metric_preview.pack(expand=True, fill="both")

    def stage_metric(self):
        name, evidence = self.edit_name.get().strip(), self.edit_evidence.get().strip()
        if not name or not evidence:
            raise ValueError("Describe the metric and its observable evidence")
        value = {
            "id": self.edit_id.get().strip(), "version": self.edit_version.get().strip(),
            "type": self.edit_type.get(), "documentation": {"name": name, "evidence": evidence},
        }
        if value["type"] == "deterministic":
            value["evaluator"] = self.edit_evaluator.get()
            value["expected"] = self.evidence_rules(self.edit_rules, self.edit_phrases)
        else:
            rubric = self.edit_rubric.get("1.0", "end").strip()
            value.update(provider=self.edit_provider.get(), model=self.edit_model.get().strip(),
                         threshold=float(self.edit_threshold.get()), rubric_version=f'{value["id"]}-{value["version"]}',
                         rubric=rubric)
        self.metric_draft = self.workspace.stage_metric(value)
        show_text(self.metric_preview, self.metric_draft.read_text(encoding="utf-8"))
        self.status.set(f"Metric draft staged at {self.metric_draft}")

    def try_metric(self):
        self.stage_metric()
        self.start_run(self.metric_draft)

    def publish_metric(self):
        self.stage_metric()
        if messagebox.askyesno("Publish metric", "Add this draft to the workspace's metric registry?", parent=self.root):
            result = self.workspace.publish_metric(self.metric_draft)
            self.status.set(f"Published {result.name}")

    def build_goldens(self):
        parent = self.golden_tab
        self.golden_source = []
        self.golden_imported_case = None
        left = self.section(parent, "Dataset")
        right = self.section(parent, "Case")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        right.grid(row=0, column=1, sticky="nsew")
        parent.columnconfigure((0, 1), weight=1, uniform="goldens")
        parent.rowconfigure(2, weight=1)
        self.golden_dataset = self.field(left, 1, "Dataset ID")
        self.golden_version = self.field(left, 2, "Dataset version", "v1")
        self.golden_metrics = self.field(left, 3, "Metric IDs", "response-expectations")
        self.case_id = self.field(left, 4, "Case ID")
        self.case_split = self.field(left, 5, "Split", "development", SPLITS)
        self.case_group = self.field(left, 6, "Case group", "main", ("main", "edge"))
        self.case_family = self.field(left, 7, "Scenario family")
        self.case_source = self.field(left, 8, "Source", "synthetic", ("synthetic", "real"))
        self.case_origin = self.field(left, 9, "Source or provenance")
        self.case_prompt = self.field(right, 1, "Prompt")
        self.case_phrases = self.field(right, 2, "Expected answer phrases")
        self.case_rules = self.field(right, 3, "Extra expectations (JSON)")
        self.case_answer = self.field(right, 4, "Reviewed answer for replay")
        controls = ttk.Frame(parent)
        controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=10)
        self.action(controls, "Stage case and preview", self.stage_case, primary=True)
        self.action(controls, "Publish dataset version", self.publish_dataset)
        self.golden_preview = self.text_box(parent, 12, readonly=True)
        self.golden_preview.grid(row=2, column=0, columnspan=2, sticky="nsew")

    def evidence_rules(self, additional, phrases):
        rule = json.loads(additional.get()) if additional.get().strip() else {}
        if not isinstance(rule, dict):
            raise ValueError("Extra rules must be a JSON object")
        if values := csv(phrases.get()):
            rule["answer_contains"] = values
        return rule

    def stage_case(self):
        case_id = self.case_id.get().strip()
        dataset, version = self.golden_dataset.get().strip(), self.golden_version.get().strip()
        imported = self.golden_imported_case or {}
        previous = imported if imported.get("id") == case_id else {}
        case = {
            **previous, "id": case_id, "split": self.case_split.get(), "group": self.case_group.get(),
            "scenario_family": self.case_family.get().strip(), "prompt": self.case_prompt.get().strip(),
            "expected": self.evidence_rules(self.case_rules, self.case_phrases),
            "provenance": {**previous.get("provenance", {}), "source": self.case_source.get(),
                           "origin": self.case_origin.get().strip()},
        }
        answer = self.case_answer.get()
        if answer and answer != (case.get("run") or {}).get("final_response"):
            if previous:
                raise ValueError("Keep the selected capture intact or create a separate case with a new ID")
            case["run"] = {"id": f"manual:{dataset}:{version}:{case_id}", "agent_version": "manual-review",
                           "final_response": answer, "tool_calls": []}
        self.dataset_draft = self.workspace.stage_case(dataset, version, csv(self.golden_metrics.get()), case,
                                                       seed_cases=self.golden_source if previous else ())
        show_text(self.golden_preview, read(self.dataset_draft))
        self.status.set(f"Dataset draft staged at {self.dataset_draft}")

    def publish_dataset(self):
        if self.dataset_draft is None:
            raise ValueError("Stage and review at least one case first")
        if messagebox.askyesno("Publish dataset", "Publish this staged dataset as a new revision?", parent=self.root):
            path = self.workspace.publish_dataset(self.dataset_draft)
            self.input_kind.set("dataset")
            self.input_path.set(str(path))
            self.split.set("")
            self.metric_ids.set("")
            self.status.set(f"Published {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open the local Pomona Windows app.")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        return run_worker(args.worker)
    root = tk.Tk()
    if args.smoke:
        root.withdraw()
    app = Desktop(root, args.workspace)
    if args.smoke:
        root.update_idletasks()
        root.destroy()
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
