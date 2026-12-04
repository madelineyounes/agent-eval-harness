# Use Pomona on Windows

Download the `pomona-windows` artifact from the [Windows desktop build](https://github.com/madelineyounes/agent-eval-harness/actions/workflows/windows-desktop.yml). Extract the whole archive and open `Pomona.exe`. The portable app includes Python and the built-in metrics. Open or create a workspace folder for your evaluations.

To run the source checkout with Python 3.12 or later and Tk installed, use the following commands.

```powershell
python -m pip install -r requirements.txt
python -m agent_eval.desktop
```

## Run an evaluation

On **Runs**, choose a JSON suite or a dataset folder. Select the split and any metric overrides. Use the replay runner for captured evidence. Choose **mock-docs** for the offline documentation fixture or **ollama-docs** with an installed model for live answers. Select a provider and model explicitly if the evaluation includes an LLM judge. The app asks before sending evidence to a cloud judge. An optional API key is passed to that evaluation process and cleared from the form.

Click **Run evaluation**. You can watch progress and cancel the worker while it runs. Finished reports are saved in the selected SQLite history. On **History**, filter by suite, date, outcome, or metric. Open a case or attempt to read its evidence. Select two compatible rows to compare them. Use **Import JSON** or **Export JSON** to move reports between workspaces.

## Configure metrics and golden cases

On **Metrics**, name the metric and describe the evidence. Choose an existing deterministic evaluator and its rules, or define a judge model, rubric, and threshold. Stage the draft, inspect the YAML preview, and try it on the input selected on **Runs**. Publish the approved version to your workspace's metrics folder. Add a new evaluator to the engine if no existing deterministic rule covers your evidence. [Metric schema](metric-yaml.md)

On **Goldens**, enter the dataset ID and version, case prompt, expected evidence, provenance, and split. Provide a reviewed answer when creating a simple replay case. To reuse a full recorded trace, choose a specific passing case or attempt in **History** and stage its golden proposal. The app asks whether to include the complete reviewed capture. Review the staged cases, then publish a new dataset revision. The app selects that revision on **Runs**. [Golden datasets](golden-datasets.md)

The app stores draft definitions, proposals, and job logs in `.pomona` in the workspace. Published metric YAML and dataset versions are ordinary files you can review in Git. The default history is `artifacts/eval-history.sqlite3`.
