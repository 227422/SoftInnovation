# 模块三收官轮：BERT ONNX INT8 与级联交付

## 结论

**本轮工程交付完成，模型质量未达到“直出准确率≥97%、覆盖率≥70%”的联合目标，已停止模型实验，不启动第三轮。**

固定三折OOF和一次全量训练均已完成。最终CPU部署包为 **153,657,994字节（153.66MB）**，`cascade` 已接入真实后端，并通过Mock异常测试及最终模型包联调。没有真实API请求，因此本报告不提供真实两级级联准确率。

本轮覆盖率优先策略的准确率比首轮下降1.13个百分点、覆盖率增加4.44个百分点。第二轮不能作为已达标模型上线；首轮包保留作比较与回滚，两轮都未满足联合目标。这是两轮固定配方的实测结果，不是所有轻量BERT方案的理论极限。

## 450条真实后端验收

模型与策略冻结后，由后端`.venv`调用`decide_many(..., backend="local_onnx")`，每策略完整运行一次。推理仅使用`CPUExecutionProvider`，没有规则直出、缓存特征拼接或API参与。450条是既有历史development回归集，不是全新盲测。

| 方案 | 正确／直出 | 直出准确率 | 直出覆盖率 | 待核数量 |
|---|---:|---:|---:|---:|
| 首轮（两策略相同） | 315／332 | 94.88% | 73.78% | 118 |
| 收官轮：准确率优先 | 0／0 | 不适用 | 0.00% | 450 |
| 收官轮：覆盖率优先 | 330／352 | **93.75%** | **78.22%** | 98 |

严格准确率策略在固定OOF候选网格内没有满足风险门槛的候选，`target_met=false`，因此全部返回`review`。这不表示准确率为0%，也不表示450条全部被模型分错。

覆盖率优先策略的准确率Wilson 95%区间为90.72%～95.84%；本机Mac ARM64 CPU的450条推理耗时约37.11秒。两策略都未达联合目标。覆盖率优先的准确率变化为 **−1.129518个百分点**，同时低于97%，触发本轮停止条件。

| 金标类别 | 总数 | 直出／正确 | 该类直出准确率 | 该类覆盖率 |
|---|---:|---:|---:|---:|
| excluded | 106 | 65／52 | 80.00% | 61.32% |
| competition | 68 | 53／51 | 96.23% | 77.94% |
| further_study | 37 | 32／32 | 100.00% | 86.49% |
| employment | 14 | 6／4 | 66.67% | 42.86% |
| daily | 225 | 196／191 | 97.45% | 87.11% |

另列的1条`review`诊断不计入450分母：严格策略返回待核，覆盖率策略仍误判为competition。就业验证样本仅14条，不能据此推断稳定的类别表现。

原始证据：[metrics.json](metrics.json)、[首轮对比](comparison.json)、[逐条预测](coverage-predictions.jsonl)、[错例](coverage-direct-errors.jsonl)、[类别与诊断明细](error-summary.json)、[独立审计与正文证据](delivery-review.md)。

## 错例与当前限制

22条直出错误由 **13条误放行、4条误排除、5条主题误分** 组成；首轮对应为7、6、4条。22条不是全部新增错误：12条首轮也错，10条首轮处于review而本轮错误直出。首轮另5条错误转为review，没有首轮直出错例在本轮被直接改对。

正文复核主要发现以下边界，未改动任何金标：

- **通知提到学生，但执行人是管理人员或对象不在当前服务范围。** 新生心理普测信息导入通知只向心理专干开放操作；毕业资格审核要求学院填表上报；高中毕业生招生、往届校友调查也被模型放行。空正文的导师征集通知只有标题，缺少足够主体证据。
- **报道与学生应核对的结果仍难区分。** 参观总结、国家奖学金人物事迹被放行；反过来，包含具体获评项目或入选作品的报道被排除。仅有“学生、获奖、活动”等主题词不足以判断读者能据此办理或核对什么。
- **长文中的学生入口容易被弱化。** 开放课题指南中段允许在读博士申请，活动报道尾部仍有营员招募。512-token首尾截取存在遗漏中段依据的风险，但本轮没有额外重跑截取实验，不能把它当作已证明的唯一原因。
- **主题优先级仍有混淆。** 按勤工助学安排的校内就业助理被判为employment，服务于竞赛的实训营被判为further_study，国际交流资助办法被按升学理解。停水通知的学生适用范围、混合报名与资助事项等边界可留给内容方人工复核，本轮成绩仍严格按原金标计算。

**兜底API只能接收review，无法纠正这22条直出错误。** 在这450条、冻结的覆盖率策略及不复核直出结果的条件下，即便API将98条review全部答对，整体最多为`(330+98)/450=95.11%`。这是该回归集上的条件性算术上限，不是API实测成绩或模型泛化上限。

本轮交付保留安全降级能力和两轮模型包；不自动启用本轮模型作为达标分类服务。真实API质量与完整级联成绩需在校园网/VPN条件具备后另行验收。

## 数据、训练与阈值冻结

- 原划分不变：1612训练、101校准、450回归、1条review诊断、10条模板排除。101条缺school记录继续只作校准，语料文件未改动。两批历史200篇及其14个记录文件hash均保持一致。
- 三折留出538／537／537条，每折只用另外1074／1075／1075条拟合。三折留出互斥且并集恰为1612；按标签及首轮模板审计方法分组，未发现跨训练、校准、验证集的模板重叠。
- 四次拟合都从已核验的原始`google-bert/bert-base-chinese`初始化，不继承首轮或其他折权重。固定3epoch、seed 20261204、batch 2、累积8、梯度裁剪1；冻结embeddings和前4层。后8层分两档学习率1e-5／2e-5，pooler及分类头3e-5。
- 每个训练部分独立计算逆平方根类别权重，归一化后限制在0.75～1.5；五类交叉熵加0.5倍准入交叉熵，不增模型头。训练使用MPS，导出检查、OOF与最终验收全部使用CPU。
- 各折先导出逐通道INT8，再用101条拟合该折温度、生成留出预测。全部1612条OOF记录来自CPU单条推理，没有用450条选模型或阈值。
- 固定分差网格为`0、0.50、0.55……0.95`，概率门槛固定0。accuracy要求直出准确率和已放行样本准入正确率Wilson95下界均≥97%，再最大化覆盖；coverage要求覆盖≥70%，再最大化准确率区间下界。
- coverage在OOF上选择分差0.80，1081／1161正确，准确率93.11%、覆盖率72.02%。最终模型温度为1.0；101条复核74／77正确（96.10%），覆盖率76.24%，也未达联合目标。复核结果单独记录，没有改动OOF阈值或`target_met`。

OOF置信区间只用于开发风险筛选，受折间相关性和候选选择影响，不能解释为真实部署准确率保证。101条也不足以证明97%的可靠下界。

证据：[分折清单](fold-manifest.json)、[第1折](fold-0-oof.json)、[第2折](fold-1-oof.json)、[第3折](fold-2-oof.json)、[最终冻结策略](final-policies.json)、[验收前冻结指纹](pre-evaluation-freeze.json)、[运行来源](run-provenance.json)。

## 模型包、资源与工程验收

最终目录：`.runtime/module3-onnx-round2/final/package/`，只包含`model.int8.onnx`、`tokenizer.json`、`manifest.json`，合计153,657,994字节，低于400MB上限。模型SHA256为`718f93250b873e9862e355e7d9ea85dcc408690ab4eb5355c444cb66b6c7bd2b`。

四个模型的32条转换检查均达到首选类别一致率100%。最终包的INT8平均绝对logit误差为0.04520，最大误差0.37360；沿用原门槛，没有放宽校验。全部FP32中间图在校验通过后删除；三折训练权重和量化包经OOF留档及hash核对后清理，保留最终训练权重、部署包和小型审计记录。

本轮`.runtime/`新增观测峰值 **973,687,083字节（约0.974GB）**，收尾保留约564.8MB，低于批准的2GB。监测每2秒采样，并在大文件写入前预检余量；原有环境目录无新增占用。零下载、零新依赖、零新虚拟环境，原底座及首轮大文件保留。见[资源记录](resource-usage.json)。

相关回归：485 passed、3 skipped；其中2项因后端无torch，在原训练环境用独立微型断言通过；另1项真实包测试显式启用后1 passed。87项cascade Mock用例包含在485项内。仅有既有Starlette/AnyIO弃用提示。

最终包联调使用真实CPU模型和`decide_many`，只在HTTP边界使用Mock：直出零API、低置信度成功返回、403降级均通过。单元测试另外覆盖未配置、超时、网络错误、非法JSON/类别/证据、并发批次取消、超长响应和凭据回显。测试不读取真实`.env`，不连接外网。独立代码及交付审查通过；策略发布中断可凭冻结记录恢复，不重新推理或选阈值。

当前实机是Mac ARM64。ONNX包及CPU推理路径满足跨平台部署形式，**Linux x86_64实机仍未验收**；既有ORT Linux轮子要求glibc≥2.28。本轮未下载容器或虚拟机。证据：[工程检查](engineering-checks.json)、[最终包Mock联调](cascade-mock.json)、[模型清单](model-manifest.json)。

## 配置与运行

后端新增`cascade`可选模式，公共Decision结构与数据库模式不变。正常的低置信度结果才进入API；本地模型故障或原文不可靠直接待核。对象、时效、竞赛和持久化继续复用原入口。

配置使用`CAMPUS_NOTICE_TOPICS`、`CAMPUS_NOTICE_ONNX_DIR`、`CAMPUS_NOTICE_ONNX_POLICY`。本轮accuracy策略已禁用直出；coverage虽可运行，质量未达标。示例仅说明调用方式，不是上线达标声明：

```sh
PYTHONPATH=backend/src CAMPUS_NOTICE_ONNX_DIR=.runtime/module3-onnx-round2/final/package CAMPUS_NOTICE_ONNX_POLICY=coverage .venv/bin/python -m campus_backend.notice_decisions classify document.json --backend local_onnx
```

显式使用`--backend cascade`时读取`CSU_LLM_BASE_URL`、`CSU_LLM_API_KEY`、`CSU_LLM_MODEL`、`CSU_LLM_TIMEOUT_SECONDS`、`CSU_LLM_BATCH_TIMEOUT_SECONDS`。环境变量优先，项目根`.env`只补未设置的五项且不执行其内容。单条默认30秒、上限300秒；批次默认60秒、上限600秒，均为有限正数，连接最多2秒、最多4并发。总时限覆盖排队和响应读取，不重试、不重定向。

客户端使用既有httpx发送基础Chat Completions请求，不要求服务端支持`response_format`扩展。只发送必要的公开通知摘录，校验返回类别、准入关系及连续原文引文；配置不全、403等错误、超时、网络或解析失败均返回review，不输出凭据或原始错误响应。

训练与导出入口为`python -m campus_backend.notice_decisions.bert_round2`的`init/train/export/collect-fold/finalize-policies`；本轮全部已执行，**不得重跑拟合或开启第三轮**。训练/导出使用`.runtime/small-classifier-2026-11-18/.venv/bin/python`；OOF收集、最终校准和以下验收使用后端`.venv/bin/python`。已使用的验收命令：

```sh
PYTHONPATH=backend/src .venv/bin/python -B -m campus_backend.notice_decisions.bert_training evaluate --package .runtime/module3-onnx-round2/final/package --output docs/verification/module3/onnx-int8-round2
PYTHONPATH=backend/src CAMPUS_TEST_ONNX_PACKAGE=.runtime/module3-onnx-round2/final/package .venv/bin/python -B -m pytest backend/tests/test_notice_cascade_package.py -q -s --tb=short
```

[已批准方案](../onnx-int8-round2-plan.md)及[提交文件清单](changed-files.txt)提供范围与追踪入口。CSU真实接口此前的403仍待校园网/VPN验证，本轮不以Mock通过替代这一验收。
