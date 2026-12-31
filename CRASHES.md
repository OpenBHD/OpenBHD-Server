# Crash reports

The native program can record one local fault category. **Nothing is sent automatically.** A new crash can replace an older marker. A forced shutdown or a crash before startup finishes may leave no report.

## Review a crash

The client and launcher offer a review on the next desktop launch. Send shares that one report. Discard clears it. Cancel or Later keeps it for another launch.

On Linux you can also run the affected executable with `--crash-report`. The dedicated host uses this command on both platforms and never prompts remote players. Stop the host first and use the same service account and state directory. Type `SEND` to submit, `DELETE` to discard or press Enter to defer. No game files are needed to review a marker.

## Privacy

The HTTPS request to Sentry contains a random event ID, native platform, severity and the displayed summary with application, OS, CPU architecture and fault category. There are no logs, paths, usernames, command lines, chat, server addresses, stack traces or memory dumps in the payload. This limits diagnosis to broad categories. Include reproduction steps in a separate issue if you can share them safely.

Sentry sees the network IP when receiving a request. The projects have IP scrubbing enabled. Location information may still be inferred. See [Sentry privacy information](https://sentry.io/privacy/).

Linux stores a one-byte marker in `$XDG_STATE_HOME/OpenBHD` or `~/.local/state/OpenBHD`. The host prefers `STATE_DIRECTORY` when set. Windows uses `%LOCALAPPDATA%`. Only remove the relevant application's fault file while the process is stopped.

## Disable reporting

Set `OPENBHD_CRASH_REPORTS=0` before starting the process to disable capture, review and sending. This preserves existing markers. For a build without the reporter, set `OPENBHD_REPORTS=0` before running the native build script. These switches do not control operating system crash services.

## Offline verification

Run the following on Linux with a C++17 compiler and libcurl development headers. The probe triggers an abort in a disposable child, checks file permissions, sanitization, deferral and deletion, and verifies that the disabled probe has no ingestion endpoint. It never submits a report.

`sh .github/test-crash.sh host server`
