import os
from datetime import timedelta

from sqlalchemy import select

from .core.config import DEMO_MODE
from .core.db import SessionLocal
from .core.security import hasher
from .models import (
    Meeting,
    MeetingAccess,
    Participant,
    TranscriptSegment,
    User,
    now,
)
from .schemas import MeetingAnalysis
from .services.protocols import save_analysis


def main():
    with SessionLocal() as db:
        email = os.getenv("ADMIN_EMAIL", "admin@example.test")
        password = os.getenv("ADMIN_PASSWORD")
        if not db.scalar(select(User.id)):
            if not password or len(password) < 12:
                raise RuntimeError("Set ADMIN_PASSWORD with at least 12 characters")
            db.add(
                User(
                    email=email,
                    full_name="Администратор",
                    password_hash=hasher.hash(password),
                    role="ADMIN",
                )
            )
            db.commit()
        if not DEMO_MODE or db.scalar(select(Meeting.id).where(Meeting.demo.is_(True))):
            return
        demo_password = os.getenv("DEMO_PASSWORD")
        if not demo_password or len(demo_password) < 12:
            raise RuntimeError("Set DEMO_PASSWORD with at least 12 characters")
        users = {}
        for role, name in [
            ("OPERATOR", "Елена Смирнова"),
            ("MANAGER", "Алексей Петров"),
            ("PARTICIPANT", "Дана Ахметова"),
        ]:
            email = role.lower() + "@demo.test"
            user = db.scalar(select(User).where(User.email == email))
            if not user:
                user = User(
                    email=email,
                    full_name=name,
                    password_hash=hasher.hash(demo_password),
                    role=role,
                )
                db.add(user)
                db.flush()
            users[role] = user
        meeting = Meeting(
            title="Рабочее совещание по запуску сервиса",
            description="Явно помеченный учебный пример. Не результат обработки реальной записи.",
            meeting_date=now() - timedelta(days=1),
            created_by=users["OPERATOR"].id,
            language="ru",
            duration=180,
            demo=True,
            processing_status="DEMO",
        )
        db.add(meeting)
        db.flush()
        people = []
        for i, role in enumerate(["OPERATOR", "MANAGER", "PARTICIPANT"]):
            person = Participant(
                meeting_id=meeting.id,
                full_name=users[role].full_name,
                user_id=users[role].id,
                speaker_id=f"SPEAKER_0{i}",
                position={
                    "OPERATOR": "Секретарь",
                    "MANAGER": "Руководитель проекта",
                    "PARTICIPANT": "Аналитик",
                }[role],
            )
            db.add(person)
            people.append(person)
            db.add(
                MeetingAccess(
                    meeting_id=meeting.id,
                    user_id=users[role].id,
                    can_edit=role == "MANAGER",
                )
            )
        db.flush()
        lines = [
            (
                0,
                24,
                "SPEAKER_00",
                "Сегодня обсуждаем запуск сервиса и подготовку инструкции для пользователей.",
            ),
            (
                25,
                53,
                "SPEAKER_01",
                "Решили запустить пилот на одном подразделении. Масштабирование обсудим после оценки результатов.",
            ),
            (
                54,
                87,
                "SPEAKER_02",
                "Я, Дана Ахметова, подготовлю инструкцию для пользователей к 2026-10-01.",
            ),
            (
                88,
                120,
                "SPEAKER_01",
                "Нужно закончить отчёт. Исполнителя и срок сейчас не назначаем.",
            ),
            (
                121,
                151,
                "SPEAKER_00",
                "Зафиксировано решение о пилоте, поручение Дане и задача по отчёту без назначенного исполнителя.",
            ),
            (152, 180, "SPEAKER_02", "Келесі кездесуде пилот нәтижелерін талқылаймыз."),
        ]
        segments = []
        for start, end, speaker, text in lines:
            segment = TranscriptSegment(
                meeting_id=meeting.id,
                start_time=start,
                end_time=end,
                speaker_id=speaker,
                text=text,
                raw_text=text,
            )
            db.add(segment)
            segments.append(segment)
        db.flush()
        result = MeetingAnalysis.model_validate(
            {
                "agenda_items": [
                    {
                        "title": "Запуск пилота",
                        "summary": "Обсуждение пилотного запуска и подготовки материалов.",
                        "evidence_segment_ids": [segments[0].id],
                    }
                ],
                "discussion_summary": "Участники обсудили запуск пилота в одном подразделении и инструкцию для пользователей. Масштабирование отложено до оценки результатов.",
                "decisions": [
                    {
                        "text": "Запустить пилот в одном подразделении.",
                        "evidence_segment_ids": [segments[1].id],
                        "confidence": 1,
                        "requires_review": False,
                    }
                ],
                "action_items": [
                    {
                        "description": "Подготовить инструкцию для пользователей.",
                        "assignee_name": "Дана Ахметова",
                        "deadline": "2026-10-01T00:00:00Z",
                        "evidence_segment_ids": [segments[2].id],
                        "confidence": 1,
                        "requires_review": False,
                    },
                    {
                        "description": "Закончить отчёт.",
                        "assignee_name": None,
                        "deadline": None,
                        "evidence_segment_ids": [segments[3].id],
                        "confidence": 1,
                        "requires_review": True,
                    },
                ],
                "final_summary": "Согласован пилотный запуск. Поручения требуют проверки и утверждения руководителем. Келесі кездесуде пилот нәтижелерін талқылаймыз.",
                "warnings": [
                    "ДЕМО: протокол и транскрипт загружены из учебного набора, AI не запускался.",
                    "У отчёта не назначены исполнитель и срок.",
                ],
            }
        )
        protocol = save_analysis(db, meeting, result)
        protocol.origin = "demo"
        from .models import ActionItem

        task = db.scalar(
            select(ActionItem).where(
                ActionItem.meeting_id == meeting.id,
                ActionItem.assignee_name == "Дана Ахметова",
            )
        )
        task.participant_id = people[2].id
        db.commit()


if __name__ == "__main__":
    main()
