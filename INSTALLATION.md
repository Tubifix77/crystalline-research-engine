# Windows PowerShell Installation Guide

This guide walks you through installing **Crystalline Research Engine** (CRE) on Windows using PowerShell. It covers prerequisites, editable installation, optional extras, verification, and PATH troubleshooting.

---

## Prerequisites

| Item | Details |
|------|---------|
| **Python** | 3.8+ is the declared compatibility range (as per pyproject.toml). Install from <https://www.python.org/downloads/windows/> and ensure the *Add Python to PATH* option is checked. Testing on newer versions may vary; use a version verified by the project where possible.
| **Git** | <https://git-scm.com/download/win>. The command `git --version` should work in PowerShell.
| **Ollama** | Required for the default claim extraction, citation verification, and synthesis clients. Install from <https://ollama.com> and verify by running `ollama --version`.
| **Python user scripts directory** | `cre-research.exe` will be installed here; this directory is not automatically on the system PATH.

Optional:
- **Ollama models** – `ollama pull nomic-embed-text` and `ollama pull llama3.1`.
- **Sentence Transformers** – for an alternative embedding backend.
- **Tesseract** – if you need OCR for scanned PDFs.

---

## Clone and editable install

```powershell
# Clone the repository
git clone https://github.com/Tubifix77/crystalline-research-engine.git
cd crystalline-research-engine

# Editable install with optional extras for development and Ollama support
py -m pip install -e ".[dev,ollama]"

# (Optional) Install Playwright browser dependencies for testing
py -m playwright install chromium
```

The `-e` flag creates a symbolic link to the source, so any code changes you make are immediately available. The extras install the optional dependencies listed in the `pyproject.toml`.

---

## Verify the installation

```powershell
# Basic help
cre-research --help
cre-research ingest --help
```

Both commands should display usage information without errors.

---

## PATH troubleshooting on Windows

During testing we found that `cre-research.exe` is installed in the *Python user Scripts* directory, which is not on the system PATH. PowerShell therefore cannot find `cre-research` unless you specify the full path.

### 1. Locate the user Scripts directory

```powershell
# Determine the base directory used by pip for user installs
$UserBase = (py -m site --user-base).Trim()
$CRE = Join-Path $UserBase "Scripts\cre-research.exe"

# Verify it exists
Test-Path $CRE
```

### 2. Run the executable directly

```powershell
& $CRE --help
```

You should see the help output for the command.

### 3. Temporarily add the Scripts directory to the PATH for this PowerShell session

```powershell
$env:Path += ";$(Join-Path $UserBase 'Scripts')"
cre-research --help
```

This change is **temporary**; it disappears when the PowerShell window is closed. For a permanent solution, add the directory to your user PATH via the System Settings GUI.

---

## Common problems

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `cre-research` not recognized | The Scripts directory is not on the PATH | Use the temporary PATH method above or add it permanently |
| `py` command not found | Python is not on the PATH | Re‑install Python and ensure *Add Python to PATH* is checked |
| Import errors for `cre` | Development dependencies missing | Run `py -m pip install -e ".[dev,ollama]"` again |
| Ollama model not found | Ollama service not running or model not pulled | Start Ollama (`ollama serve`) and pull required models (`ollama pull llama3.1`) |

---

## Summary

1. Clone the repo.
2. Install an editable, development‑ready environment.
3. Verify the `cre-research` command.
4. Resolve PATH issues by adding the user Scripts folder temporarily or permanently.
5. Ensure Ollama is running and the necessary models are available.

Happy researching!
