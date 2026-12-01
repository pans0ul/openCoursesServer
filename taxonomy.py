"""Course subject taxonomy and conservative title-based classification."""

TAXONOMY = {
    "数学与统计": ["数学基础", "微积分", "线性代数", "概率论", "数理统计", "应用数学"],
    "自然科学": ["物理", "化学", "生物", "天文学", "地球科学", "地理", "海洋与环境科学"],
    "计算机与信息": ["计算机基础", "软件工程", "人工智能", "数据科学", "网络与安全", "信息系统"],
    "工程与技术": ["机械", "电子与通信", "自动化", "土木", "材料", "化工", "环境工程", "能源", "交通", "航空航天"],
    "农林与食品": ["农学", "林学", "畜牧与兽医", "水产", "食品科学", "农业工程"],
    "医学与健康": ["基础医学", "临床医学", "公共卫生", "药学", "护理", "中医学", "口腔医学"],
    "经济与金融": ["经济学", "金融", "会计", "国际贸易", "产业与发展经济"],
    "管理与商业": ["管理学", "工商管理", "市场营销", "运营与供应链", "创业与创新"],
    "法律与公共事务": ["法学", "政治学", "公共管理", "公共政策", "国际关系"],
    "社会科学与心理": ["社会学", "人类学", "心理学", "传播学", "社会工作", "人口研究"],
    "人文与历史": ["哲学", "历史", "考古", "文学", "语言学", "宗教与文化研究"],
    "语言与教育": ["外语", "中文作为第二语言", "翻译", "教育学", "课程与教学", "教育技术"],
    "艺术与设计": ["美术", "音乐", "戏剧与影视", "摄影", "设计", "建筑与规划"],
    "体育与生活": ["体育", "运动科学", "营养与健康", "生活技能"],
    "跨学科与通识": ["可持续发展", "气候变化", "科学传播", "数字人文", "综合通识", "其他/待分类"],
}

# More specific subjects appear before broader terms to keep the first match useful.
_RULES = [
    ("体育与生活", "运动科学", ("运动生理学", "运动心理学")),
    # 具体公开课/讲座标题（中国大学公开课、网易公开课、名校讲座）
    ("人文与历史", "宗教与文化研究",
     ("佛经", "佛学", "佛教", "金刚经", "心经", "坛经", "buddhism", "buddhist", "sutra", "宗教")),
    ("社会科学与心理", "心理学",
     ("freud", "skinner", "emotion, and reason", "conscious of the present", "development of thought",
      "language in the brain", "your brain", "like to be a baby", "情商", "认知", "李玫瑾")),
    ("管理与商业", "创业与创新", ("乔布斯", "steve jobs")),
    ("法律与公共事务", "法学", ("物权法", "民法", "刑法", "宪法")),
    ("医学与健康", "临床医学", ("手术", "人体", "解剖", "生理功能")),
    ("管理与商业", "工商管理", ("商解", "孙子兵法", "孙子")),
    ("跨学科与通识", "综合通识", ("科学是什么", "女性：关注", "通识")),
    ("社会科学与心理", "心理学", ("情绪管理", "如何管理情绪")),
    ("工程与技术", "材料", ("材料力学",)),
    ("工程与技术", "环境工程", ("环境工程", "水污染控制工程", "污染控制工程")),
    ("医学与健康", "口腔医学", ("口腔",)),
    ("医学与健康", "中医学", ("中医", "针灸", "中药")),
    ("医学与健康", "药学", ("药理", "药学", "药物")),
    ("医学与健康", "护理", ("护理",)),
    ("医学与健康", "公共卫生", ("公共卫生", "流行病", "健康生活", "疾病防治")),
    ("医学与健康", "临床医学", ("临床", "诊断学", "肿瘤", "生理学", "皮肤病", "医学")),
    ("农林与食品", "畜牧与兽医", ("兽医", "畜牧", "动物医学")),
    ("农林与食品", "林学", ("林学", "森林", "林业")),
    ("农林与食品", "水产", ("水产", "渔业")),
    ("农林与食品", "食品科学", ("食品", "饮食", "茶文化", "茶学")),
    ("农林与食品", "农学", ("农学", "农业", "作物", "植物学", "园艺", "育种")),
    ("计算机与信息", "人工智能", ("人工智能", "机器学习", "machine learning", "深度学习", "神经网络", "artificial intelligence")),
    ("计算机与信息", "软件工程", ("软件工程", "程序设计", "编程", "software engineering")),
    ("计算机与信息", "网络与安全", ("网络安全", "信息安全", "安全对抗", "密码学", "cybersecurity")),
    ("计算机与信息", "数据科学", ("数据科学", "数据分析", "数据挖掘", "data science")),
    ("计算机与信息", "计算机基础", ("计算机", "computer science", "algorithm", "算法", "数据结构", "data structure", "操作系统", "组成原理")),
    ("数学与统计", "线性代数",
     ("线性代数", "linear algebra", "线代", "特征值", "特征向量", "linear equations", "matrices",
      "matrix", "elimination", "nullspace", "column space", "fundamental subspaces", "eigenvalue",
      "eigenvector", "determinant", "vector space", "a = lu", "spaces r^n", "solving ax",
      "basis, and dimension", "matrix spaces")),
    ("数学与统计", "微积分", ("微积分", "calculus", "高等数学", "微分", "积分", "微分方程")),
    ("数学与统计", "数理统计", ("统计学", "statistics", "统计", "spss")),
    ("数学与统计", "概率论", ("概率论", "probability", "概率与数理")),
    ("数学与统计", "应用数学", ("数学分析", "高等代数", "数学")),
    ("自然科学", "物理",
     ("物理", "physics", "力学", "量子", "电磁学", "信号与系统", "mechanics", "classical mechanics",
      "vectors", "vector operators", "displacement vector", "wave-particle", "schrödinger",
      "hydrogen atom", "multielectron", "atomic energy levels", "热学", "热含", "热力学",
      "vector decomposition", "position vector", "average velocity", "going between representations")),
    ("自然科学", "化学",
     ("化学", "chemistry", "有机化学", "无机化学", "物理化学", "chemical principles", "lewis structures",
      "vsepr", "formal charge", "periodic table", "atomic structure", "orbitals", "covalent", "ionic bonds")),
    ("自然科学", "生物", ("生物", "biology", "生理学", "微生物", "生物化学", "生态")),
    ("自然科学", "天文学", ("天文学", "天体", "宇宙")),
    ("自然科学", "地理", ("地理", "地质", "地球科学", "海洋科学")),
    ("自然科学", "海洋与环境科学", ("环境", "气候", "海洋", "生态")),
    ("工程与技术", "电子与通信", ("电子", "电路", "通信", "信号处理")),
    ("工程与技术", "自动化", ("自动化", "控制理论", "控制工程")),
    ("工程与技术", "机械", ("机械", "制造工程")),
    ("工程与技术", "土木", ("土木", "建筑结构", "防震", "交通设计")),
    ("工程与技术", "能源", ("能源", "电力系统")),
    ("工程与技术", "材料", ("材料力学", "材料", "纳米材料")),
    ("经济与金融", "会计", ("会计", "财务报表")),
    ("经济与金融", "金融", ("金融", "finance", "投资学", "个人理财", "货币", "证券")),
    ("经济与金融", "国际贸易", ("国际贸易", "国际经济")),
    ("经济与金融", "经济学", ("经济", "economics", "宏观", "微观", "博弈论", "经济原理")),
    ("法律与公共事务", "法学", ("法学", "法律", "law", "justice", "公正")),
    ("法律与公共事务", "政治学", ("政治学", "政治哲学", "政府与政治")),
    ("法律与公共事务", "国际关系", ("国际关系", "外交")),
    ("法律与公共事务", "公共管理", ("公共管理", "行政管理")),
    ("管理与商业", "运营与供应链", ("物流", "供应链", "运营管理")),
    ("管理与商业", "工商管理", ("管理", "management", "组织行为", "人力资源", "商业", "企业")),
    ("管理与商业", "市场营销", ("市场营销", "营销")),
    ("管理与商业", "创业与创新", ("创业", "创新创业")),
    ("社会科学与心理", "心理学", ("心理", "情绪管理")),
    ("社会科学与心理", "社会学", ("社会学", "社会心理", "社会工作")),
    ("社会科学与心理", "传播学",
     ("传播学", "新闻", "公关与沟通", "口才", "演讲", "沟通", "社交礼仪")),
    ("人文与历史", "哲学",
     ("哲学", "philosophy", "philosophies", "康德", "伦理学", "老子", "诸子", "哲思", "道家", "道德经",
      "daodejing", "daoism", "dao of", "论语", "analects", "confucian", "儒", "孔子", "孟子", "庄子",
      "中哲")),
    ("人文与历史", "历史",
     ("历史", "history", "唐诗鉴赏史", "中国古代史", "历史地理", "梦溪笔谈", "沈括", "左传", "史料")),
    ("人文与历史", "文学", ("文学", "唐诗", "诗词", "鲁迅", "写作", "阅读")),
    ("语言与教育", "外语", ("法语", "法国语言", "英语", "日语", "德语", "语言", "语法")),
    ("语言与教育", "翻译", ("翻译", "口译")),
    ("语言与教育", "教育学", ("教育学", "教育心理", "教学", "课程", "大学生职业")),
    ("语言与教育", "教育技术", ("教育技术", "在线教育")),
    ("人文与历史", "宗教与文化研究", ("文化研究", "宗教", "艺术与科技")),
    ("艺术与设计", "音乐", ("音乐", "昆曲", "小提琴", "乐器", "声乐", "作曲")),
    ("艺术与设计", "美术", ("艺术史", "美术", "名画", "审美")),
    ("艺术与设计", "摄影", ("摄影",)),
    ("艺术与设计", "设计", ("设计", "平面设计", "建筑设计", "穿搭", "服装")),
    ("艺术与设计", "戏剧与影视", ("电影", "影视", "戏剧", "斯皮尔伯格")),
    ("艺术与设计", "建筑与规划", ("建筑", "城市规划")),
    ("体育与生活", "体育", ("体育", "运动科学", "运动训练")),
    ("体育与生活", "营养与健康", ("营养", "健康", "养生")),
]


def classify_course(title):
    """Return (一级学科, 二级学科); unknown titles stay explicitly unclassified."""
    text = (title or "").casefold()
    for category, subcategory, keywords in _RULES:
        if any(keyword.casefold() in text for keyword in keywords):
            return category, subcategory
    return "跨学科与通识", "其他/待分类"


def classics_tags(title):
    """Add searchable umbrella/tradition tags for Chinese classics courses."""
    text = (title or "").casefold()
    confucian = ("论语", "孟子", "中庸", "大学之道", "《大学》", "儒家", "孔子", "左传",
                 "阳明", "confucian", "analects", "the great learning")
    buddhist = ("佛教", "佛学", "佛经", "佛典", "金刚经", "心经", "坛经", "buddhism", "buddhist",
                "diamond sutra", "heart sutra", "sutra")
    buddhist_text = ("佛经", "佛典", "金刚经", "心经", "坛经", "diamond sutra", "heart sutra", "sutra")
    taoist = ("道家", "道教", "道德经", "老子", "庄子", "daoism", "taoism", "daoist", "taoist", "the dao")
    taoist_text = ("道德经", "老子", "庄子", "daodejing", "tao te ching", "zhuangzi")
    chinese_philosophy = ("中国哲学史", "中国哲学", "传统文化")
    groups = (confucian, buddhist, taoist, chinese_philosophy)
    if not any(any(word.casefold() in text for word in group) for group in groups):
        return []

    tags = ["国学", "Chinese classics"]
    if any(word.casefold() in text for word in confucian):
        tags.extend(("儒家经典", "Confucian classics"))
    if any(word.casefold() in text for word in buddhist):
        tags.extend(("佛学", "Buddhist studies"))
    if any(word.casefold() in text for word in buddhist_text):
        tags.extend(("佛家典籍", "Buddhist scriptures"))
    if any(word.casefold() in text for word in taoist):
        tags.extend(("道家思想", "Daoist philosophy"))
    if any(word.casefold() in text for word in taoist_text):
        tags.extend(("道家经典", "Daoist classics"))
    if any(word.casefold() in text for word in chinese_philosophy):
        tags.extend(("中国哲学", "Chinese philosophy"))
    return tags
