# Partnership and Resource Needs

**English** | [中文](partnership.md)

This document introduces the project, the resources it currently needs, and ways to collaborate.
Metrics follow [`/api/health`](https://openeduserver.kamaday.me/api/health) and the README.

## 1. The project in one sentence

GuozhenServer aggregates metadata and subtitles for **free open courses** on Bilibili, YouTube,
NetEase Open Courses, and similar platforms. It offers course search, subtitle timestamp search,
MCP / A2A endpoints, and AI course Q&A; videos still play on the original platform.

## 2. Current status (2026-12)

| Metric | Status |
|--------|--------|
| Course catalog | 217 courses (Bilibili 56 / YouTube 81 / NetEase Open Courses 80) |
| Courses with searchable subtitles | 136 (Bilibili 55 / YouTube 81) |
| Subtitle segments | ~1.63 million |
| Subject coverage | 15 top-level subjects, all with courses |
| Production shape | Cloudflare Workers + Turso, pages and API on the same domain |
| Open capabilities | REST search, Agent Q&A, MCP with 8 tools, A2A, API keys and quotas |

Known gaps:

- NetEase Open Courses currently has metadata only, no subtitles;
- about 37% of courses are not yet searchable by subtitle;
- 27 second-level subjects have fewer than 3 courses;
- platform rating data is not integrated yet, only on-site user ratings;
- the Agent relies on free models, so latency and rate limits are unstable.

## 3. Resources we need

| Resource | Purpose | Current bottleneck | Preferred collaboration |
|----------|---------|--------------------|-------------------------|
| Database / storage | Store courses, subtitles, and the FTS index | Turso free tier is 5 GB, currently ~0.5 GB; an estimated ~3.3 GB at 1000 courses with subtitles | Sponsor Turso / libSQL quota, or provide equivalent SQLite-compatible storage |
| LLM API | Course Q&A and retrieval augmentation | Free models hit 429 and respond in 3–5 seconds with variable quality | Provide stable model quota or usage-based discounts |
| Ingestion and sync compute | Scheduled metadata collection and stats refresh | Currently run manually on a local machine | CI / scheduled job quota, or a stable egress IP |
| Platform authorization | Integrate more course platforms such as Chinese University MOOC and XuetangX | Platforms must issue an AppID / written authorization | Help with platform onboarding or provide an authorization channel |
| Legal and compliance | Subtitle indexing, privacy policy, platform terms | Terms are still templates and need professional review | Legal counsel or compliance review support |
| Server / CDN | Origin fallback, backups, and monitoring | The edge build is primary; the origin is not continuously deployed | Sponsor origin hosting or object storage backup space |

## 4. Ways to collaborate

### 1. Data / platform partnership

- Platforms provide a public course catalog or an official API;
- Subtitles are indexed within the authorized scope; videos are never downloaded or hosted;
- Search results keep the course title, timestamp, and original platform link.

### 2. Infrastructure sponsorship

- Database, LLM, CDN, backup storage;
- Supporters are credited on the about page / README (visibility agreed by both sides);
- No exchange of user personal data, and no ads unrelated to courses.

### 3. Content co-building

- Universities, teachers, and open course authors provide subtitles or course lists that may be
  used publicly;
- Submit in the format described in [CONTRIBUTING.en.md](../CONTRIBUTING.en.md), and data is
  imported after spot checks;
- Contributors keep attribution; the project only indexes and searches.

### 4. Institutional access

- Submit purpose, plan, and contact through the site's "Apply for access" form;
- The free plan defaults to 1,000 calls/month; enterprise plans are approved by quota;
- API keys, MCP, and A2A share one authentication and usage-tracking system.

## 5. Boundaries

- Courses that require payment to learn are not included for now;
- No video downloading, cracking, watermark removal, or bypassing platform restrictions;
- User emails, API keys, sessions, and call details are never sold;
- Subtitles from unauthorized platforms are never used for training or redistribution.

## 6. Contact

- GitHub issue: title it with `[合作]`;
- Site "Apply for access": leave a contact email in the form;
- Email: `idvdpans0ul@163.com`, `pans0ul@163.com`.
