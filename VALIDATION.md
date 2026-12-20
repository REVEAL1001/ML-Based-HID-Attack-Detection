# RC1 validation record

Windows 11, Python 3.13.14 and PyInstaller 6.22.3. Run the commands in the README from the repository root. No real keyboard input was generated or collected for these checks.

| Result | Coverage |
| --- | --- |
| PASS | 15 unittest cases including Windows imports, model digest and feature order, synthetic worker scoring, error recording, device deduplication, database integrity, rollback, lock contention and interrupted session recovery |
| PASS | AppTest empty history, historical selection controls, live shared review persistence and note storage |
| PASS | Matched staged sources and default files on repeated preparation, three executable files, restrictive default policy and four allowed ProjectData files |
| PASS | Packaged agent help and packaged SOC health, process ownership and rendered device view with isolated storage |
| PASS | Local ZIP integrity check. SHA-256 `fe33b0eacfa4297e26a07d07bbacc42680719ee299bc9b68d7e5c36db0a0f6a6` |
| PASS | pip check. PyPI version metadata returned no listed advisories for the ten direct requirements at check time |
| WARN | Default port 8501 already served the previous release. The smoke test used a temporary loopback port. No existing process was stopped |
| WARN | PyInstaller warnings are listed in the changelog. The current dependency review excludes transitive vulnerability coverage |
| WARN | The SOC and console staging files were refreshed before their builds while the agent was building. The agent was built before adding the optional test port to listener checks. The model loader was unchanged |
| NOT TESTED | Full frozen monitoring and SHAP, physical device movement, real foreground switching, tray/GUI interaction, clean-machine deployment and byte-identical rebuilds |

The scorer test deliberately submits one invalid timing fraction. The expected result is a processing error row followed by successful persistence of the valid fixture. An error log for that fixture is expected. The lab must complete [manual acceptance](ACCEPTANCE.md) before publication.
