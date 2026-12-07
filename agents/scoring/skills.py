"""Small skills vocabulary (canonical name -> aliases) used by the offline engine and offline JD writer."""
import re

VOCAB: dict[str, list[str]] = {
    "Python": ["python", "python3"],
    "Java": ["java"],
    "JavaScript": ["javascript", "js", "ecmascript"],
    "TypeScript": ["typescript"],
    "C++": ["c++"],
    "C#": ["c#", "csharp"],
    "Go": ["golang"],
    "Rust": ["rust"],
    "PHP": ["php"],
    "Ruby": ["ruby", "ruby on rails"],
    "Kotlin": ["kotlin"],
    "Swift": ["swift"],
    "R": [],
    "SQL": ["sql", "t-sql", "pl/sql"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "Redis": ["redis"],
    "SQLite": ["sqlite"],
    "REST APIs": ["rest api", "rest apis", "restful", "restful api", "restful apis"],
    "GraphQL": ["graphql"],
    "FastAPI": ["fastapi"],
    "Django": ["django"],
    "Flask": ["flask"],
    "Node.js": ["node.js", "nodejs"],
    "Express": ["express.js", "expressjs"],
    "React": ["react", "react.js", "reactjs"],
    "Angular": ["angular"],
    "Vue": ["vue", "vue.js", "vuejs"],
    "Web Development": ["web development", "web developer", "web developers", "web application", "web applications",
                        "web app", "web apps", "website", "websites"],
    "Backend Development": ["backend", "back-end", "back end", "server-side", "server side"],
    "Frontend Development": ["frontend", "front-end", "front end"],
    "Full-Stack Development": ["full-stack", "full stack", "fullstack"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "Tailwind CSS": ["tailwind", "tailwindcss"],
    ".NET": [".net", "dotnet", "asp.net"],
    "Spring Boot": ["spring boot", "springboot"],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services"],
    "Azure": ["azure"],
    "GCP": ["gcp", "google cloud"],
    "Terraform": ["terraform"],
    "CI/CD": ["ci/cd", "cicd", "continuous integration", "continuous delivery"],
    "MLOps": ["mlops"],
    "DevOps": ["devops"],
    "Git": ["git", "github", "gitlab"],
    "Linux": ["linux", "ubuntu"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning"],
    "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "scikit-learn": ["scikit-learn", "sklearn"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "LLMs": ["llm", "llms", "large language model", "large language models"],
    "LangChain": ["langchain"],
    "LangGraph": ["langgraph"],
    "Datasets": ["dataset", "datasets", "data set", "data sets"],
    "Data Pipelines": ["data pipeline", "data pipelines", "etl pipeline", "etl pipelines"],
    "Data Analysis": ["data analysis", "data analytics"],
    "Data Visualization": ["data visualization", "data visualisation"],
    "Tableau": ["tableau"],
    "Power BI": ["power bi", "powerbi"],
    "Excel": ["microsoft excel", "ms excel"],
    "ETL": ["etl"],
    "Spark": ["spark", "pyspark"],
    "Kafka": ["kafka"],
    "Airflow": ["airflow"],
    "Streamlit": ["streamlit"],
    "Selenium": ["selenium"],
    "Pytest": ["pytest"],
    "Unit Testing": ["unit testing", "unit tests"],
    "Agile": ["agile", "scrum", "kanban"],
    "Jira": ["jira"],
    "Microservices": ["microservices", "microservice"],
    "System Design": ["system design"],
    "Cybersecurity": ["cybersecurity", "cyber security", "information security"],
    "Figma": ["figma"],
    "UI/UX Design": ["ui/ux", "ux design", "ui design", "user experience"],
    "Project Management": ["project management"],
    "Communication": ["communication skills"],
    "Leadership": ["leadership", "team lead", "led a team"],
    "Recruitment": ["recruitment", "talent acquisition"],
    "Customer Service": ["customer service", "customer support"],
    "Sales": ["sales"],
    "SEO": ["seo"],
    "Accounting": ["accounting", "bookkeeping"],
}

_LEFT = r"(?<![A-Za-z0-9+#])"
_RIGHT = r"(?![A-Za-z0-9+#])"


def aliases_for(skill: str) -> list[str]:
    """All lowercase spellings to look for. Unknown skills match only their own text."""
    key = skill.strip().lower()
    for canon, al in VOCAB.items():
        if canon.lower() == key or key in al:
            return sorted({canon.lower(), *al}, key=len, reverse=True)
    return [key]


def _tolerant(alias: str) -> str:
    """Regex for a free-form skill: plural/singular and space/hyphen variants ('pipelines' ~ 'pipeline')."""
    words = [w for w in re.split(r"[\s\-]+", alias.strip()) if w]
    parts = []
    for w in words:
        stem = w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        parts.append(re.escape(stem) + "(?:s|es)?")
    return r"[\s\-]+".join(parts)


def skill_regex(skill: str) -> re.Pattern:
    key = skill.strip().lower()
    known = any(canon.lower() == key or key in al for canon, al in VOCAB.items())
    if known:
        alts = "|".join(re.escape(a) for a in aliases_for(skill) if a)
    else:  # free-form skill typed by HR: be tolerant of plurals
        alts = _tolerant(key)
    return re.compile(f"{_LEFT}(?:{alts}){_RIGHT}", re.I)


def find_skills_in_text(text: str) -> list[str]:
    """Canonical vocabulary skills mentioned in text (single-letter skills like R are skipped)."""
    out = []
    for canon, al in VOCAB.items():
        if len(canon) == 1:
            continue
        if skill_regex(canon).search(text):
            out.append(canon)
    return out
