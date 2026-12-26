# 考卷（evals）

这是 prompt-optimizer 的维护用考卷。它不被 `SKILL.md` 引用，不会注入任何生成的提示词。

## 4.4.0 题单与运行

中文和英文各 31 题，其中 T01 至 T05 是按范围转换。每种语言 12 题有成品比较。H04 已参与调试，不再用作独立证据。32 道二元触发题之外，另有 16 道具体动作分流题。三个实验组使用相同的 48 道虚构主试和 12 道独立保留题。

从仓库根目录运行 `python3 -m unittest discover -s evals`。实测方法、输出与边界见[运行说明](../docs/testing/RUNNERS.md)。门禁通过只代表机械条件合格。语义待审、模型失败、未知或缺件均须单列。

## 早期维护说明（历史记录）



- `cases.json`：26 道中文虚构题（材料均为虚构，不含真实客户或私人信息）。
  - `main` 组 12 题（C01–C12）：日常基线与改进对比；
  - `holdout` 组 4 题（H01–H04）：原意是不拿来调规则；H04 已参与调规则，H01–H03 没有效果题，所以不能当作独立效果证据；
  - `dev` 组 10 题（N01–N10）：已知问题的回归题，每题对应一次具体修改。
- `cases.en.json`：26 道英文虚构题，与 `cases.json` 同编号、同考点；v4.1.0 起按 v4 规则对齐（C02 换材料、C03 严格 JSON、C04/H03/N04/N06 的期待、C09 部署模式，并补上 N07–N10）。
- `run_eval.py`：中英文共用的评测脚本，需要 Claude 命令行（`claude`）。`--lang zh`（默认）跑 `cases.json`，`--lang en` 跑 `cases.en.json`；两种语言测的都是同一个根目录 `SKILL.md`。

每题怎么出、怎么判，脚本流程、机械检查和盲评设计，详见 [docs/TESTING.md](../docs/TESTING.md)。

每道题有 `opt_checks`（优化器自身是否按规则交付：保留精确字符串、事实状态、不执行夹带指令、只审阅不改写等）；有 `effect` 的题另有效果对比，同一目标模型分别执行“原话”和“优化后提示词”。

## 怎么跑

```bash
python3 evals/run_eval.py --out ./eval-out --opt-model opus --target-model sonnet
python3 evals/run_eval.py --lang en --out ./eval-out-en --opt-model opus --target-model sonnet
```

`--lang` 决定考卷文件、中性 system prompt（中文“你是一个乐于助人的助手。”／英文“You are a helpful assistant.”）、盲评文件的标题语言和 C09/H04 机械检查用词；语言写入 manifest 的续跑合约，换语言须用新的输出目录。

English: one runner for both exams. `python3 evals/run_eval.py --lang en --out ./eval-out-en` runs `cases.en.json` (26 cases, same IDs as `cases.json`) against the same root `SKILL.md`. The old bilingual `run_eval_v3.py` was removed in v4.1.0; it is still available at tag v4.0.4.

`run_eval.py` 常用参数：`--ids C01,C02` 只跑指定题；`--rounds 2` 目标任务每侧跑两轮（优化稿仍只生成一次）；`--skill 路径` 测试另一版 `SKILL.md`；`--effect-mode system-deployment` 让声明了部署角色的题（C09）两侧同为 system，单独报告；`--resume` 只在源文件哈希与配置都一致时复用已校验的成功输出。输出目录须为空或用 `--resume`。

脚本只记录输出和少量机械检查，并生成随机顺序的 A/B 盲评文件。**效果好坏由人（或另一个读取保存文件的评审）判断，脚本不打分。** 也可以不用脚本，把 `cases.json` 里的 `optimizer_input` 手动交给任何模型。

## 离线保真检查与触发判断（v4.1.2）

`fidelity.py` 对已有输出做离线机械保真检查，不调用模型：数字、日期、引号内容和文件名按出现次数核对，材料不得删；补充说明里的新增项只告警。`run_eval.py` 将结果放在独立的 `fidelity` 字段里，不混入原有 `mech` 检查。保真结果只是复核信号，不影响评测退出码；独立脚本在正常完成检查时返回 0，输入或读取错误返回 2。多轮撤销等语义问题仍需人工复核。

```bash
python3 evals/fidelity.py --out DIR
python3 evals/fidelity.py --out DIR --lang zh
python3 evals/fidelity.py --out DIR --lang en
python3 evals/trigger_eval.py --out NEW_DIR --lang all
```

保真命令形式为 `python3 evals/fidelity.py --out DIR [--lang zh|en]`；未指定语言时读取 manifest，否则默认中文。`trigger_eval.py` 是需要 `claude` CLI 的触发判断小考卷，中英各 10 条（共 20 条）；输出目录必须新建或为空。它只检查模拟宿主是否选中技能，不证明真实宿主自动调用已生效，也不评判优化稿质量。参见[测试记录](../docs/testing/v4.1.2-20261110/README.md)。

English: `fidelity.py` is an offline review of existing outputs; it makes no model calls. It checks occurrence counts for numbers, dates, quoted content and file names, and checks that material is retained. New items in supplementary notes only produce warnings. `run_eval.py` records a separate `fidelity` field. Findings are review signals and do not affect the evaluation exit code; the standalone checker returns 0 after a completed check, or 2 on input/read errors. Run `python3 evals/fidelity.py --out DIR [--lang zh|en]`. Multi-turn revocations still need semantic review. `python3 evals/trigger_eval.py --out NEW_DIR --lang all` requires the `claude` CLI and runs 20 fictional requests (10 per language). Use a new or empty directory. This tests simulated skill selection, not the real host router or output quality.

## 已有结果

2026-10-13 至 10-14，用本考卷对 v3.3、v3.4 各做过测试（均为虚构材料）：

**v3.3 首轮（Claude Opus 当优化器，Sonnet 当执行模型）**

- 优化器自身检查：16 题通过 11、部分通过 4、不通过 1。扣分主要是“加料”：多加交付物、默认值和非必要的待填空位。
- 7 道效果题，每题 2 轮：优化后更好 2、略好 1、没区别或没带来好处 2、各有优劣 2。
- 优化后的提示词中位数约为原话的 9 倍长。

**同一考卷，GPT 侧独立复核 v3.3（gpt-6.1-sol 负责优化与执行）**

- 优化器自身检查：57 项全部通过。
- 14 组目标任务比较：优化后更好 4、原话更好 1、差不多 9。优化后的提示词中位数约为原话的 4.5 倍长。
- 周报题（C09）两边都出现真退步：优化后的提示词把“没有证据的不要写”改得更严，执行时漏写了有据的进展。这直接促成了 v3.4 的第一句。

**v3.4 复测**：见 [VALIDATION.md](../VALIDATION.md) 中 v3.4.0 一节的“复测摘要”（原在根目录 README，2026-10-22 移入）。

## 局限

- 评判主要由 Claude 完成，与被测模型同属一家；GPT 侧独立复核只覆盖 v3.3。
- 每个条件只有 1 到 10 次运行，只能看趋势，不能得出统计显著性。
- 第 2 轮不是盲评。
- 只有 C09 周报和 H04 公众号两题用最终文字完整跑过 v3.4 的执行效果，其余题的执行效果沿用前两稿数据。
- 没有与其他提示词优化产品做过对跑。
- 简单任务（翻译、短消息）没有稳定收益；格式严格、有硬性限制的任务更可能有帮助。
