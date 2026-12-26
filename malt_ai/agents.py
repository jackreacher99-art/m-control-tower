from dataclasses import dataclass, field
from typing import List

AGENT_ROLES = [
    "Research Agent",
    "Security Agent",
    "Website Analysis Agent",
    "Code Intelligence Agent",
    "Data Analysis Agent",
    "Verification Agent",
    "Reporting Agent",
    "Automation Agent",
    "Memory Agent",
    "Project Intelligence Agent",
]


@dataclass
class SubTask:
    agent: str
    description: str
    depends_on: List[str] = field(default_factory=list)
    status: str = "Pending"


class AgentManager:
    def plan(self, prompt: str) -> List[SubTask]:
        t = (prompt or "").lower()
        tasks = [SubTask("Project Intelligence Agent", "Bağlam ve oturum geçmişini eşleştir")]
        if any(k in t for k in ("tara", "denetle", "alarm", "webhook", "500")):
            tasks.append(SubTask("Website Analysis Agent", "Hedef URL ve tarama kaydını incele", ["Project Intelligence Agent"]))
            tasks.append(SubTask("Security Agent", "Güvenlik başlıkları ve riskleri değerlendir", ["Website Analysis Agent"]))
        if any(k in t for k in ("araştır", "arastir", "kaynak")):
            tasks.append(SubTask("Research Agent", "Çoklu kaynak taraması ve doğrulama", ["Project Intelligence Agent"]))
        tasks.append(SubTask("Verification Agent", "Çelişki ve kaynak kontrolü yap", [tasks[-1].agent]))
        tasks.append(SubTask("Reporting Agent", "Bulguları özetle ve dışa aktarım hazırla", ["Verification Agent"]))
        return tasks
