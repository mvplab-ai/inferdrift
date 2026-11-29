# Recorded output

This directory contains the output of the commands that gave the results in
[10. Validation](../10-validation.md). The output is not changed, with two
exceptions: progress lines are removed, and local file paths are removed.

| File | Command | Result |
|---|---|---|
| `qwen3-0.6b_01_baseline_fp16.txt` | `baseline` of the 16-bit model, 5 runs | Baseline recorded |
| `qwen3-0.6b_02_check_fp16_before-fix.txt` | `check` of the 16-bit model, before the change of section 4.6 | `INCONCLUSIVE` |
| `qwen3-0.6b_03_check_fp16.txt` | `check` of the 16-bit model, after the change | `PASS` |
| `qwen3-0.6b_04_check_q8_0.txt` | `check` of the 8-bit model | `FAIL` |
| `qwen3-0.6b_05_check_q4_K_M.txt` | `check` of the 4-bit model | `FAIL` |
| `qwen3-8b_01_baseline.txt` | `baseline` of `qwen3:8b`, 3 runs | Baseline recorded |
| `qwen3-8b_02_check_same_model.txt` | `check` of `qwen3:8b` against its own baseline | `PASS` |

## How to make sure that the documents agree with the recorded output

```bash
python docs/results/verify.py
```

The program reads the files in this directory. It compares each number in the
table of section 10.2 and in the table of `README.md` with the recorded
output. An automatic test does the same comparison each time the tests run.

## Output that was not recorded

- The check of `inkling-2-mini` against the `qwen3:8b` baseline (section 10.3)
  was shown on the screen only. No file contains it.
- The evidence files of these runs are not in the repository. They contain
  each prompt and each reply, and they are large.
