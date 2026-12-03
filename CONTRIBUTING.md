# 贡献指南

**中文** | [English](CONTRIBUTING.en.md)

感谢你帮助补全公开课索引。参与前请先阅读本文件和
[课程目录与收录标准](doc/mvp_course_taxonomy_draft.md)。

## 一、可以贡献什么

| 方式 | 适合 | 入口 |
|------|------|------|
| 推荐课程 | 没有代码经验，只提供课程名 / BV 号 | [推荐课程 Issue](.github/ISSUE_TEMPLATE/recommend_course.md) |
| 添加 BV 号 | 会改文本文件，愿意提 PR | 编辑 `courses_list.txt` |
| 提交字幕 JSONL | 有 `.vtt` / `.srt`，或想贡献 YouTube 字幕 | 本文「字幕 JSONL」 |
| 修复分类 / 脚本 / 页面 | 开发者 | 直接提 PR |

## 二、收录标准

- **只收录免费课程**：课程学习内容需要付费才能访问的不收录；证书、教材等增值服务收费不影响收录。
- **收费状态不确定**：先标为 `unknown` 暂存，核实免费后再改为 `free`；`unknown` 不会进入公开搜索。
- **不下载、不托管视频**：只保存课程元数据和授权范围内的字幕片段。
- **平台规则优先**：平台没有授权批量采集时，不要提交通过绕过登录、反爬或付费墙得到的数据。
- **分类使用现有目录**：一级 / 二级学科必须来自 [学科目录](doc/mvp_course_taxonomy_draft.md)；
  无法判断时留空，由 `taxonomy.py` 自动分类，不要硬塞到不相关的类别。
- **去重**：同一课程不同学期 / 版本 / 语言，只有内容确实不同才分别收录，并在标题或标签里注明。
- **时间戳**：`start_ms` / `end_ms` 使用整数毫秒，`end_ms >= start_ms`；没有有效时间戳的字幕不要提交。

## 三、字幕 JSONL 格式

每行一条字幕。最小示例：

```json
{"course":{"platform":"B站公开课","title":"线性代数","url":"https://www.bilibili.com/video/BV1xx411c7mQ","access_type":"free"},"video_id":"BV1xx411c7mQ-123456","start_ms":18780,"end_ms":24270,"text":"字幕文字","source_url":""}
```

B站多分P课程请额外提供分P信息，搜索命中后才能跳到正确分P：

```json
{"course":{"platform":"B站公开课","title":"数据结构","url":"https://www.bilibili.com/video/BV1nJ411V7bd","access_type":"free"},"video_id":"BV1nJ411V7bd-141713718","page_index":12,"part_title":"第12讲 栈","start_ms":65000,"end_ms":70000,"text":"栈和队列","source_url":""}
```

字段说明：

| 字段 | 必填 | 说明 |
|------|------|------|
| `course.platform` / `course.title` / `course.url` | 是 | 课程元数据 |
| `course.access_type` | 是 | `free` / `paid` / `unknown`；`paid` 会被拒绝导入 |
| `course.category` / `subcategory` | 否 | 必须同时使用学科目录里的名称 |
| `course.tags` / `course_type` / `course.rating` | 否 | 见 README「JSONL 格式说明」 |
| `video_id` | 否 | 视频 / 分P唯一标识；同一课程不同分P必须不同 |
| `page_index` | 否 | B站分P序号，从 1 开始，必须与 `video_id` 配套 |
| `part_title` | 否 | B站分P标题 |
| `start_ms` / `end_ms` | 是 | 整数毫秒 |
| `text` | 是 | 字幕文字 |
| `source_url` | 否 | 字幕来源 |

生成与导入：

```bash
# B站导出（不写数据库）
python3 scripts/ingest_bilibili.py --bvids BV1xx411c7mQ --export my_subtitles.jsonl

# VTT / SRT 转换
python3 scripts/converters/vtt_to_jsonl.py --file lecture.vtt \
    --platform "Coursera" --title "机器学习" --url "https://..." \
    --output my_subtitles.jsonl

# 本地导入并检查
python3 scripts/ingest.py --captions my_subtitles.jsonl
python3 scripts/ingest.py --courses course_metadata.jsonl
```

不要提交 `data/`、数据库、`.env`、导出产物或生成的 `workers/guozhen-api/public/`。

## 四、本地检查

提交 PR 前至少运行：

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
node --check app.js && node --check account.js
node --test workers/guozhen-api/test/worker.test.mjs
python3 tests/e2e_smoke.py
```

涉及采集脚本时，请额外说明：

- 使用的平台和授权方式；
- 新增 / 修改的课程数量；
- 字幕条数、时间戳范围和是否包含多分P映射；
- 是否运行过 `python3 scripts/reclassify.py` 或 `python3 scripts/dedupe_subtitles.py`。

## 五、PR 约定

- 提交信息使用 Conventional Commits：`feat:` / `fix:` / `docs:` / `chore:`。
- 一个 PR 只做一件事；不要混入无关的格式化或数据文件。
- PR 描述里写清楚：改了什么、为什么、如何验证、影响哪些模块。
- 涉及课程数据时，附上课程链接和抽查结果（至少 1 条字幕命中 + 跳转落点）。
- 新增公开接口、字段或数据库字段时，同步更新 README / `doc/` 和测试。
- 不自动 push 到主分支，不提交密钥、Cookie、Token 或用户隐私数据。

## 六、数据问题反馈

发现错误课程、失效链接、字幕错位或分类不当，请开 Issue 并附上：

- 课程链接 / BV 号；
- 出错的时间戳或截图；
- 期望的分类或正确链接。

维护者会在下次同步时修正；紧急问题请直接 @ 维护者。
