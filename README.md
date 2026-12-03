# Source-grounded research figures and academic presentations

九个可独立复用的 Agent Skills，面向科研示意图、真实数据图表、生物机制、实验装置、图形摘要及学术 PPT。重点不是生成一张漂亮的位图，而是把实际研究材料转换为**可编辑、可导出、可复核**的图稿或演示文稿。

## 作品目录

| Skill | 主要用途 | 入口 |
|---|---|---|
| `schematic-generate-edit` | 流程、结构、关系示意图的生成和局部编辑 | [SKILL.md](skills/schematic-generate-edit/SKILL.md) |
| `data-chart-generate-edit` | 源单元格驱动的科研图表与编辑 | [SKILL.md](skills/data-chart-generate-edit/SKILL.md) |
| `bio-mechanism-pathway` | 生物激活、抑制、结合、修饰、转运和区室机制 | [SKILL.md](skills/bio-mechanism-pathway/SKILL.md) |
| `apparatus-technical-route` | 实验装置、物料/信号连接及技术路线 | [SKILL.md](skills/apparatus-technical-route/SKILL.md) |
| `graphical-abstract` | 有明确中心主张的图形摘要 | [SKILL.md](skills/graphical-abstract/SKILL.md) |
| `paper-to-academic-ppt` | 论文证据链到学术演示文稿 | [SKILL.md](skills/paper-to-academic-ppt/SKILL.md) |
| `academic-ppt-generate-edit` | 学术 PPT 生成、指定页编辑、版本差异与回滚 | [SKILL.md](skills/academic-ppt-generate-edit/SKILL.md) |
| `academic-report-organization` | 按论证逻辑组织学术汇报 | [SKILL.md](skills/academic-report-organization/SKILL.md) |
| `academic-ppt-template-adapt` | 真实母版、布局、占位符和主题的适配 | [SKILL.md](skills/academic-ppt-template-adapt/SKILL.md) |

## 核心能力

### 可编辑科研绘图

以实体、关系、分组及来源记录构建 IR，再产生分层 SVG、PNG、PDF 和审计信息。SVG 保留真实文本、对象和连线标识；提供端点/端口、折线路由、区室嵌套、自动排布、图例映射、局部编辑与实际预览。局部编辑保存前后哈希、修改对象及未触碰结构 ID。

### 数据与派生量留痕

图表选择 CSV、TSV、JSON 或 XLSX 的真实单元格，映射到柱图、线图、散点、箱线图、热图和多面板图。保存源文件哈希、原始行列、原始数值和绘制值。支持显式的对数、负对数、比值及百分比派生映射，不把缺失值补零，不从截图反推数据。

### 原生 PPTX 与模板继承

检查实际模板的 master、layouts、placeholders 与 theme，在每页组织主张、证据、讲解时间和独立备注。图片保持宽高比；只有提供实际源数值时才构建原生图表。起始 PPT 的局部编辑保留未编辑页面和备注 XML 部件，并提供结构 diff、版本与回滚。

### 科学证据与诚实边界

主研究材料约束科学语义，二手示意图不被自动当作实验依据。数值、单位、方向、层级、页面主张和来源可独立检查。证据不足、格式损坏、字体替代或渲染失败必须明确报告，不以占位图、改扩展名或虚构内容伪装成功。

## 目录结构

每份 Skill 是独立包，包含：

```text
<skill-name>/
├── SKILL.md
├── scripts/
│   ├── figurekit.py / chartkit.py 或 deckkit.py
│   ├── exportkit.py / exportoffice.py
│   ├── validatekit.py / validateppt.py
│   ├── material_probe.py
│   └── resultkit.py
└── references/
    ├── EVIDENCE.md
    ├── RUNTIME.md
    ├── VISUAL_QA.md
    ├── LIMITATIONS.md
    └── 具体 IR/Patch/PPT schema 说明
```

`data-chart-generate-edit` 和 `graphical-abstract` 另含数据图与派生值工具。PPT 技能使用 `deckkit.py` 及 `references/DECK_SCHEMA.md`。

## 使用

1. 按任务选择对应 Skill，先阅读其 `SKILL.md` 和引用的 schema。
2. 准备实际研究材料、真实源图/SVG 或 PPT 模板/起始稿；不要把占位输入当作真实材料。
3. 在任务所支持的 Agent 环境中加载相应包。若手动执行脚本，使用实际文件替换示例路径。
4. 生成 SVG/PPTX 及真实 PNG/PDF 预览，检查源映射、机械报告与逐图/逐页视觉效果。
5. 保留不确定性、失败依赖、变更记录和源证据，不把机械校验当作科学真实性或统计适当性的认证。

`figurekit.py` 使用 Python 标准库完成 IR 到 SVG。数据图需要 matplotlib/numpy，PPT 需要 python-pptx/Pillow（原生图表还使用 XlsxWriter），预览使用可用的 SVG 渲染器或 LibreOffice 与 `pdftoppm`。具体降级与失败行为见各包 `references/LIMITATIONS.md`。

```bash
python -m pip install -r requirements.txt
python skills/schematic-generate-edit/scripts/figurekit.py --help
python skills/data-chart-generate-edit/scripts/chartkit.py profile --source /path/to/actual-data.csv
python skills/paper-to-academic-ppt/scripts/deckkit.py inspect /path/to/actual-template.pptx
```

不要把 `/path/to/...` 占位路径误当作本仓库内置样本。

## 验证范围

本仓库不包含平台固定案例、预写回答、评分结果或数据出处不明的例图。验证使用明确标注合成的技术夹具，用于检查：

- SVG 生成、源 SVG 局部编辑、关系语义、自动布局和真实 PNG/PDF；
- 源单元格到数值图元及派生值的映射、轴标签和单位；
- 6 页合成 PPTX 的真实 PDF/PNG 导出、原生图表、图片比例、未编辑页保留与版本回滚。

详见 [VALIDATION.md](VALIDATION.md)。验证通过不代表任何具体研究材料上的科学语义已经被证明，也不等同于平台评审得分。

## 许可

MIT，见 [LICENSE](LICENSE)。未经许可未附带任何用户原始论文、账号、凭据、服务端日志或历史提交包。
