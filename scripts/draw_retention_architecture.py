"""Draw code-native project diagrams; no generated or altered source photos."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]


def main():
    target = ROOT / "docs/architecture-retention.png"
    if target.exists():
        raise ValueError("Existing diagram version cannot be replaced silently")
    image = Image.new("RGB", (1440, 1040), "#f5f7fb")
    draw = ImageDraw.Draw(image)
    font_path = "C:/Windows/Fonts/msyh.ttc"
    title_font = ImageFont.truetype(font_path, 36)
    head_font = ImageFont.truetype(font_path, 25)
    text_font = ImageFont.truetype(font_path, 21)
    draw.text((48, 28), "知识核验与沉淀：证据检查、审核、复用和更新", font=title_font, fill="#172b46")
    draw.text((48, 84), "同一项目中的 A / B / V / K；保留旧资料、索引和运行记录", font=text_font, fill="#53627a")

    def box(x, y, w, h, head, lines, color="#e7eefc"):
        draw.rounded_rectangle((x, y, x+w, y+h), radius=16, fill=color, outline="#bed0e7", width=2)
        draw.text((x+18, y+16), head, font=head_font, fill="#163251")
        for i, line in enumerate(lines):
            draw.text((x+18, y+58+i*31), line, font=text_font, fill="#344c66")

    def arrow(x1, y1, x2, y2, color="#617794"):
        draw.line((x1, y1, x2, y2), fill=color, width=4)
        if x2 > x1:
            draw.polygon([(x2,y2),(x2-13,y2-8),(x2-13,y2+8)],fill=color)
        elif x2 < x1:
            draw.polygon([(x2,y2),(x2+13,y2-8),(x2+13,y2+8)],fill=color)
        else:
            draw.polygon([(x2,y2),(x2-8,y2-13),(x2+8,y2-13)],fill=color)

    box(48,150,405,200,"原始资料与可追溯片段",["年报 / 公告 / 明确标记的模拟资料","公司、报告期、发布日期、哈希","文档 → PDF 页 → 原文行 → 证据 ID","原文件不覆盖；新版本单独记录"])
    box(516,150,405,200,"RAG 资料检索",["先过滤公司、报告期和可用时间","BM25 / 固定 BGE / RRF 排序","检索只提供线索；读取实际原文","既有 5086 片段索引保持原版本"])
    box(984,150,405,200,"单 Agent + 核验工具",["逐条核对数值、单位、年份、口径","原文读取 + 确定性计算 + 核验","预算内补查，缺证据明确说明","记录真实工具调用和公开结果"])
    arrow(453,250,516,250)
    arrow(921,250,984,250)
    arrow(1186,350,1186,440)
    box(984,440,405,190,"原核验记录 / 质量反馈",["问题分类、证据、检查与建议","原候选记录保持不可变","事实 / 方法 / 纠错经验候选","缺依据保留草稿"])
    box(516,440,405,190,"知识卡片审核",["可信角色 + 原文核验 + 操作理由","模型不能批准或改权限","批准 / 修改 / 拒绝，保存前后版本","演示审核不冒充独立人工审核"],"#e9f4ef")
    arrow(984,535,921,535)
    box(48,440,405,190,"受管理知识与来源依赖",["已发布 / 待复核 / 已替代 / 撤销","权限、对象、时间、条件先检查","版本与审核事件保存于 SQLite","来源更正仅影响相关依赖"],"#e9f4ef")
    arrow(516,535,453,535)
    arrow(250,630,250,728)
    box(48,728,405,180,"新会话正式知识检索",["只返回已发布且当前适用的卡片","保存实际知识 ID、版本和任务条件","草稿 / 不适用 / 待复核不作依据"],"#fff2dd")
    box(516,728,405,180,"重新核验本次原文",["经验不能代替当前原始证据","观察后续读取、核验与计算","检索到 ≠ 用对 ≠ 提高正确率"],"#fff2dd")
    arrow(453,815,516,815)
    box(984,728,405,180,"反馈与来源更新",["冲突、过期、不适用 → 问题记录","相关知识待复核 → 修订新版本","旧年度历史事实不无差别失效"],"#fff2dd")
    arrow(921,815,984,815)
    draw.text((48,970), "Streamlit 展示原文、证据、审核、版本、实际调用与验收；本阶段只证明机制可运行。",font=text_font,fill="#435973")
    target.parent.mkdir(parents=True,exist_ok=True)
    image.save(target)
    print(str(target))


if __name__ == "__main__":
    main()
