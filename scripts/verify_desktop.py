import argparse
import json
import subprocess
import tempfile
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

from agent_eval.desktop import Desktop


def check_workspace(directory, package=None):
    root = tk.Tk()
    root.withdraw()
    app = Desktop(root, directory)
    try:
        with patch("agent_eval.desktop.messagebox.askyesno", return_value=True):
            app.edit_id.set("smoke-return-window")
            app.edit_name.set("Return window")
            app.edit_evidence.set("The final answer mentions 30 days.")
            app.edit_phrases.set("30 days")
            app.stage_metric()
            assert "answer_contains" in app.metric_preview.get("1.0", "end")
            app.publish_metric()

            for field, value in (
                (app.golden_dataset, "policy"), (app.golden_version, "v1"), (app.golden_metrics, "smoke-return-window"),
                (app.case_id, "returns"), (app.case_family, "policy"), (app.case_origin, "Desktop synthetic smoke case"),
                (app.case_prompt, "How long do I have to return an order?"), (app.case_answer, "You have 30 days."),
            ):
                field.set(value)
            app.stage_case()
            assert "30 days" in app.golden_preview.get("1.0", "end")
            app.publish_dataset()

        app.start_run()
        deadline = time.monotonic() + 30
        while app.process is not None and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        assert app.process is None, "The desktop worker did not finish"
        assert app.status.get() == "Evaluation passed", app.log.get("1.0", "end")
        report_id, = app.history_tree.get_children()
        app.history_tree.selection_set(report_id)
        app.read_selection()
        assert "You have 30 days." in app.evidence.get("1.0", "end")
        app.theme.set("Dark")
        app.apply_theme()
        assert root.cget("background") == "#211c19"

        if package:
            subprocess.run([str(package), "--smoke", "--workspace", str(directory)], timeout=30, check=True)
            arguments = app.workspace.prepare_run(app.input_path.get(), kind="dataset", split="development")
            subprocess.run([str(package), "--worker", str(arguments)], timeout=30, check=True)
            report = json.loads(arguments.with_name("report.json").read_bytes())
            assert report["status"] == "pass"
            assert app.workspace.report(report["evaluation"]["id"])["status"] == "pass"
    finally:
        app.close()


def main():
    parser = argparse.ArgumentParser(description="Verify the Windows Pomona app and optional packaged executable.")
    parser.add_argument("--package", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pomona-windows-smoke-") as directory:
        check_workspace(Path(directory), args.package.resolve() if args.package else None)
    print("Windows app, golden setup, evaluation, and history evidence passed")


if __name__ == "__main__":
    main()
