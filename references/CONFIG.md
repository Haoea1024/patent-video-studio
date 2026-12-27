# project.json 配置契约

机器校验规范：同目录 `project.schema.json`。不要创造 schema 没有的字段；jsonschema 会指出具体位置。完整可运行示例在 `examples/oil.json`、`thermal.json`、`mesh.json`、`mri.json`。先读 [动画要求](ANIMATION.md)，纯文字镜头无法通过校验。

## 顶层字段

| 字段 | 含义 |
|---|---|
| schema_version | 固定 1 |
| title | 完整项目/专利名称，最多 45 字；固定显示在每页及封面顶部“机构 · 专利类型”下一行，结尾卡片最多三行 |
| closing_lines | 可选，完整项目名按语义分成 1–3 行，每行最多 18 字；拼接必须等于 title，避免自动换行拆开词语 |
| project_number | 用户资料中的项目编号；没有则用自定工作编号，不能伪造官方编号 |
| tagline | 可选，领域短标语（最多 26 字，仅作元数据保留；顶部下一行已固定显示 `title`） |
| audience | 具体企业群体，最多 40 字 |
| identity | institution、patent_type、patent_number、source_id（底部不显示专利号和进度条；结尾 CTA 卡片保留专利号） |
| maturity | label 与 source_id，缺失则 label 写“成熟度待核实”，source 指向已检查但未记载成熟度的资料 |
| contact | 可选；label（最多 40 字，填专利所属学院而非“转化办”）、source_id 必填，person（联系人称呼，如“王老师”）与 phone 按 [学院电话对照表](CONTACTS.md) 或原资料填写；**画面仅展示所属学院，并在下一行并排显示“X老师 + 电话”，不展示邮箱**。删除整个对象则不显示具体联系方式 |
| sources | id、title、location、locator；PDF 用绝对或可解释的项目相对路径与页码，网页用原始 URL 和段落 |
| facts | id、claim、source_id、locator；不要把未核实推测放成事实 |
| voice | name 默认 zh-CN-YunxiNeural，rate 默认 +45%（约 1.5 倍速清晰语速）；语音缓存会据此刷新 |
| music | path 与 credit；无配乐时用空对象，但正常请求应保留原速轻配乐 |
| cover | headline 2–3行、visual镜头类型；可选image路径、scene_id指定主视觉镜头、time选取状态（0–30秒）、intro_seconds片头展示时长（默认 1.0 秒，设为 0 则不插入片头） |
| scenes | 4–8 个镜头，最后必须 cta |
| review | facts_checked、visual_meaning_checked；自己核实完成才设 true |
| animation_script | 可选，项目专用Canvas动画JS路径；使用custom镜头时必填 |
| playback_speed | 可选，整体动画与镜头留白节奏倍率（0.5–2.0，默认 1.5） |
| theme | 可选，画面背景主题（`"light"` 默认清亮科研白底，或 `"dark"` 经典深蓝底） |

`patent_type` 只能是“发明专利 / 实用新型专利 / 外观设计专利 / 专利申请 / 技术成果”。没有号码时可写“编号待核实”，不能生成一个看起来真实的 CN 号。

路径相对 project.json。`@skill/assets/Inspired.mp3` 是随包音乐；其他新素材放在自己的项目目录。脚本拒绝不同项目共用同一个输出目录。

## 单个镜头

```json
{
  "id": "principle",
  "headline": ["再经疏水化处理", "赋予铜网分离功能"],
  "narration": "经过疏水化处理，铜网具有疏水亲油的特性，让油穿过网孔，水留在上方。",
  "evidence_ids": ["process", "separate"],
  "visual": {
    "type": "separation",
    "mode": "oil_pass",
    "demonstration": "水滴留在网面上方，油滴穿过网孔下落，展示疏水亲油表面的选择性分离。",
    "note": "原理示意 · 颜色用于区分油和水"
  }
}
```

这只是语法示例，不能用于其他机制的专利。id 用英文小写、数字、下划线/短横线且不重复；每个 headline 最多 18 字，建议 8–13；narration 最多 140 字但通常 20–55 字。evidence_ids 必须真实存在。

## 镜头类型（辅助信息与机制演示分别选择）

| type | 必填/选填 | 适用与限制 |
|---|---|---|
| flow | items 1–5 项 | 因果、流程、计算步骤；竖向节点和流动箭头 |
| compare | items 恰好 2 项；labels 可选 2 项 | 上下对比，必须有依据，不自动代表性能更强 |
| cards | items 1–5 项 | 特点、目标客户、成熟度；逐项出现，不连续多镜堆文字 |
| sensor | labels 最多 2 项；footer 可选 | 管路粒子/传感器/示意信号，只适合相符原理 |
| thermal | mode 为 hotspot 或 coil；labels/footer 可选 | 温度热点或固定两端的分段弹簧响应；并非所有散热专利都适用 |
| separation | mode 为 oil_pass 或 water_pass；labels/footer 可选 | 青色水、琥珀色油；mode 决定哪种液体在下方，先核对原理 |
| material | labels 最多 2 项 | 激光加工铜片与表面结构；不能当成任意材料工艺 |
| image | path | 合法来源/实际生成的图片，轻缓缩放，包含完整主体、不裁掉说明 |
| cta | footer 可选 | 自动读取名称、专利号（卡片内保留）、成熟度、所属学院、联系人称呼与联系电话（并排显示，不显示邮箱） |
| mri | mode 必填 | acquisition/training/iteration/reconstruction/application，磁共振数据与重建专用动画；仅中间三种计入机制演示 |
| custom | key、motion_region必填；顶层animation_script必填 | 项目自定义技术过程；共享字幕与导出。接口、坐标和示例见ANIMATION |

labels 最多 18 字、items 最多 22 字、footer 最多 24 字、note 最多 36 字。有长文本报错时应改短句，不盲目降低字体。示意曲线明确写“示意”，不可附假坐标、假测试数据。

机制镜头需填 `demonstration`（12–250字），说明对象、变化和技术作用；可填 `motion_region: [x,y,w,h]` 指定主体检查范围，custom必须填写。至少两镜机制演示，时长占非CTA正文≥35%。flow/cards/compare/image仅辅助，不计入演示。

mode 不适用的镜头不要填写。不要用 labels 把错误物理动画重新命名伪装成另一种技术。没有匹配模板时用custom编写项目专用动画，不能把整个视频降级为flow/image。详见 [ANIMATION](ANIMATION.md)。

## 封面

封面默认必做并单独交付。cover.headline每行最多13字，推荐4–10字，不照搬示例或直接放完整专利长名称。cover.visual选择正文实际使用的一类非cta图解；scene_id可精确指定匹配类型的镜头，time可选其代表状态。缺省image时自动生成图解排版封面；填image时按比例补边至1080×1920并保留原画面，不额外叠字。详见[COVER](COVER.md)。

`python scripts/pipeline.py cover PROJECT --out BUILD` 可在配音前独立运行，生成图片、手机缩略图和检查记录。没有图像服务不是省略封面的理由。封面内容随当前项目适配；图片文件缺失时应修正路径，不悄悄换掉用户指定图片。

## 完整执行顺序

1. init → 替换全部项目事实和文案。
2. validate → 修复字段、证据引用和禁读号码问题。
3. audio → 缓存按内容刷新，自动算时长，生成 captions.srt。
4. preview → 看全部镜头、motion-storyboard.jpg的三时点状态及motion-check.json，核对封面。
5. 核实 review 标志，重新 audio，再 render。
6. check 可单独重跑，validation.passed 为 true 后做目视和试听复核。

`build` 是 audio+render+check 的快捷命令，仅适合已核实的配置。不能跳过首次预览和事实审阅。
