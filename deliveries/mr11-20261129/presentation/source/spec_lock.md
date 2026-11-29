<!-- ppt-master-schema: spec-lock/v1 -->
# Execution Lock

## canvas
- viewBox: 0 0 1280 720
- format: PPT 16:9
## communication
- primary_language: zh-CN
- audience: 课程教师与小组成员
- objective: 展示真实成品并区分工程、经验质量、采用和任务效果
- core_message: 形成机制可追溯但近期数据尚未证明Agent收益
## mode
- mode: custom
- mode_behavior: 成品、机制、失败驱动迭代、证据边界依次推进
## visual_style
- visual_style: custom
- visual_style_behavior: 白底深蓝、原生图解、清晰水平表格、真实完整截图；按内容改变密度
## colors
- background: #FFFFFF
- secondary_background: #F3F7FB
- primary: #123A66
- accent: #1677C8
- secondary_accent: #007F83
- body_text: #20364E
- secondary_text: #61758C
- divider: #D8E3ED
- warning: #A16A16
- failure: #B44343
## typography
- font_family: Microsoft YaHei, Arial
- title_family: Microsoft YaHei, Arial
- body_family: Microsoft YaHei, Arial
- body: 24
- title: 36
- subtitle: 24
- annotation: 16
- small: 20
- data: 24
- display: 48
- cover: 52
## icons
- library: none
- inventory: none
## page_rhythm
- P01: anchor
- P02: dense
- P03: dense
- P04: dense
- P05: dense
- P06: dense
- P07: dense
- P08: breathing
- P09: dense
- P10: dense
- P11: dense
- P12: dense
- P13: dense
- P14: dense
- P15: dense
- P16: dense
- P17: dense
- P18: dense
- P19: dense
- P20: dense
- P21: dense
- P22: dense
- P23: dense
- P24: anchor
## pptx_structure
- mode: flat
## images
- home: images/home.png | source=user | crop=no-crop
- retrieval: images/retrieval.png | source=user | crop=no-crop
- retention: images/retention.png | source=user | crop=no-crop
- revision-result: images/revision-result.png | source=user | crop=no-crop
## forbidden
- `mask`, `<style>`, `class`, external CSS, `<foreignObject>`, `textPath`, `@font-face`, `<animate*>`, `<set>`, `<script>` / event attributes, `<iframe>`
- HTML named entities in text; write typography as raw Unicode and escape XML reserved characters
