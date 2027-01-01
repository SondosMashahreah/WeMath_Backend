# مخطط البيانات

يعرض 38 جدولًا من نماذج SQLAlchemy المحمّلة في التطبيق. لا يتصل بقاعدة الإنتاج ولا يحصر الجداول القديمة أو الخاصة بالمزوّد. مصدر تغييرات المخطط هو Alembic. يشير السهم من الجدول الحامل للمفتاح الأجنبي إلى المرجع. يبين القاموس المفاتيح والحقول الإلزامية. لا تستنتج التفرّد من السهم.

## التعلّم والحسابات

```mermaid
flowchart LR
  n0["activity_attempts"]
  n0 -->|lesson_id| n36["wemath_curriculum.lessons"]
  n0 -->|student_id| n34["users"]
  n1["assessment_results"]
  n1 -->|student_id| n34["users"]
  n16["lesson_progress"]
  n16 -->|lesson_id| n36["wemath_curriculum.lessons"]
  n16 -->|student_id| n34["users"]
  n17["notice_reads"]
  n17 -->|viewer| n34["users"]
  n18["parent_children"]
  n18 -->|child_id| n34["users"]
  n18 -->|parent_id| n34["users"]
  n23["roles"]
  n26["student_profiles"]
  n26 -->|user_id| n34["users"]
  n27["student_signals"]
  n27 -->|learner| n34["users"]
  n33["user_roles"]
  n33 -->|role_id| n23["roles"]
  n33 -->|user_id| n34["users"]
  n34["users"]
  n35["wemath_curriculum.books"]
  n36["wemath_curriculum.lessons"]
  n36 -->|unit_id| n37["wemath_curriculum.units"]
  n37["wemath_curriculum.units"]
  n37 -->|book_id| n35["wemath_curriculum.books"]
```

## المحتوى

```mermaid
flowchart LR
  n2["cms_attempt_deadlines"]
  n2 -->|attempt| n0["activity_attempts"]
  n3["cms_audit"]
  n3 -->|actor_id| n34["users"]
  n4["cms_content"]
  n4 -->|author_id| n34["users"]
  n4 -->|source_entry_id| n20["platform_entries"]
  n4 -->|workspace_id| n13["cms_workspaces"]
  n5["cms_coverage_assignments"]
  n5 -->|lesson| n36["wemath_curriculum.lessons"]
  n5 -->|team| n13["cms_workspaces"]
  n6["cms_exam_bank"]
  n6 -->|author_id| n34["users"]
  n6 -->|workspace_id| n13["cms_workspaces"]
  n7["cms_history_v1"]
  n7 -->|actor| n34["users"]
  n7 -->|content| n4["cms_content"]
  n7 -->|publisher| n34["users"]
  n8["cms_lesson_resources"]
  n8 -->|content_id| n4["cms_content"]
  n8 -->|lesson_id| n36["wemath_curriculum.lessons"]
  n9["cms_media_assets"]
  n9 -->|author_id| n34["users"]
  n9 -->|workspace_id| n13["cms_workspaces"]
  n10["cms_memberships"]
  n10 -->|user_id| n34["users"]
  n10 -->|workspace_id| n13["cms_workspaces"]
  n11["cms_published_media"]
  n11 -->|asset_id| n9["cms_media_assets"]
  n11 -->|content_id| n4["cms_content"]
  n12["cms_staff_profiles"]
  n12 -->|user_id| n34["users"]
  n13["cms_workspaces"]
```

## التحدي اليومي

```mermaid
flowchart LR
  n14["daily_attempts"]
  n14 -->|day| n15["daily_challenges"]
  n14 -->|grade| n15["daily_challenges"]
  n14 -->|student_id| n34["users"]
  n15["daily_challenges"]
```

## المنصة العامة

```mermaid
flowchart LR
  n19["platform_competition_notifications"]
  n19 -->|entry_id| n20["platform_entries"]
  n19 -->|user_id| n34["users"]
  n20["platform_entries"]
  n21["platform_teacher_documents"]
  n21 -->|book_id| n35["wemath_curriculum.books"]
  n21 -->|lesson_id| n36["wemath_curriculum.lessons"]
  n21 -->|teacher_id| n34["users"]
  n22["platform_teacher_profiles"]
  n22 -->|user_id| n34["users"]
```

## الحماية

```mermaid
flowchart LR
  n24["security_recovery"]
  n24 -->|user_id| n34["users"]
  n25["security_windows"]
```

## الصفوف

```mermaid
flowchart LR
  n28["studio_classes"]
  n28 -->|book_id| n35["wemath_curriculum.books"]
  n28 -->|owner| n34["users"]
  n29["studio_members"]
  n29 -->|learner| n34["users"]
  n29 -->|room| n28["studio_classes"]
  n30["studio_recipients"]
  n30 -->|learner| n34["users"]
  n30 -->|task| n31["studio_tasks"]
  n31["studio_tasks"]
  n31 -->|lesson| n36["wemath_curriculum.lessons"]
  n31 -->|room| n28["studio_classes"]
```

## المعلم

```mermaid
flowchart LR
  n32["teacher_games"]
  n32 -->|published_lesson_id| n36["wemath_curriculum.lessons"]
  n32 -->|teacher_id| n34["users"]
```

## activity_attempts

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | VARCHAR(36) | yes | PK |
| `student_id` | INTEGER | yes | FK → users.id |
| `lesson_id` | TEXT | yes | FK → wemath_curriculum.lessons.id |
| `activity` | VARCHAR(24) | yes |  |
| `resource_key` | VARCHAR(100) | yes |  |
| `content_revision` | VARCHAR(64) | yes |  |
| `request_key` | VARCHAR(36) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `status` | VARCHAR(16) | yes |  |
| `version` | INTEGER | yes |  |
| `checkpoint` | JSON | yes |  |
| `active_seconds` | INTEGER | yes |  |
| `hints_used` | INTEGER | yes |  |
| `interactions` | INTEGER | yes |  |
| `result` | JSON | no |  |
| `last_write_key` | VARCHAR(36) | no |  |
| `last_write_hash` | VARCHAR(64) | no |  |
| `started_at` | TIMESTAMP WITH TIME ZONE | yes |  |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes |  |
| `completed_at` | TIMESTAMP WITH TIME ZONE | no |  |

## assessment_results

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `student_id` | INTEGER | yes | FK → users.id |
| `assessment_key` | VARCHAR(120) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `score` | INTEGER | yes |  |
| `max_score` | INTEGER | yes |  |
| `recorded_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## cms_attempt_deadlines

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `attempt` | VARCHAR(36) | yes | PK, FK → activity_attempts.id |
| `due` | TIMESTAMP WITH TIME ZONE | no |  |

## cms_audit

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `actor_id` | INTEGER | yes | FK → users.id |
| `action` | VARCHAR(60) | yes |  |
| `target` | VARCHAR(120) | yes |  |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## cms_content

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `create_key` | VARCHAR(36) | no |  |
| `id` | INTEGER | yes | PK |
| `workspace_id` | INTEGER | yes | FK → cms_workspaces.id |
| `module` | VARCHAR(40) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `payload` | JSON | yes |  |
| `status` | VARCHAR(20) | yes |  |
| `version` | INTEGER | yes |  |
| `source_entry_id` | VARCHAR(80) | no | UNIQUE, FK → platform_entries.id |
| `author_id` | INTEGER | yes | FK → users.id |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## cms_coverage_assignments

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `lesson` | TEXT | yes | PK, FK → wemath_curriculum.lessons.id |
| `kind` | VARCHAR(30) | yes | PK |
| `team` | INTEGER | yes | FK → cms_workspaces.id |

## cms_exam_bank

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `workspace_id` | INTEGER | yes | FK → cms_workspaces.id |
| `kind` | VARCHAR(20) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `grade` | INTEGER | no |  |
| `topic` | VARCHAR(150) | yes |  |
| `difficulty` | VARCHAR(20) | yes |  |
| `payload` | JSON | yes |  |
| `archived` | BOOLEAN | yes |  |
| `version` | INTEGER | yes |  |
| `author_id` | INTEGER | yes | FK → users.id |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## cms_history_v1

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `content` | INTEGER | yes | PK, FK → cms_content.id |
| `version` | INTEGER | yes | PK |
| `actor` | INTEGER | no | FK → users.id |
| `action` | VARCHAR | no |  |
| `title` | VARCHAR | no |  |
| `data` | JSON | no |  |
| `stamp` | TIMESTAMP WITH TIME ZONE | no |  |
| `due` | TIMESTAMP WITH TIME ZONE | no |  |
| `publisher` | INTEGER | no | FK → users.id |
| `error` | VARCHAR | no |  |

## cms_lesson_resources

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `content_id` | INTEGER | yes | PK, FK → cms_content.id |
| `lesson_id` | TEXT | yes | FK → wemath_curriculum.lessons.id |
| `resource_type` | VARCHAR(30) | yes |  |
| `payload` | JSON | yes |  |

## cms_media_assets

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | VARCHAR(36) | yes | PK |
| `workspace_id` | INTEGER | yes | FK → cms_workspaces.id |
| `module` | VARCHAR(40) | yes |  |
| `author_id` | INTEGER | yes | FK → users.id |
| `filename` | VARCHAR(180) | yes |  |
| `kind` | VARCHAR(10) | yes |  |
| `mime` | VARCHAR(40) | yes |  |
| `size` | INTEGER | yes |  |
| `data` | BYTEA | yes |  |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## cms_memberships

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `workspace_id` | INTEGER | yes | PK, FK → cms_workspaces.id |
| `user_id` | INTEGER | yes | PK, FK → users.id |

## cms_published_media

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `content_id` | INTEGER | yes | PK, FK → cms_content.id |
| `asset_id` | VARCHAR(36) | yes | PK, FK → cms_media_assets.id |

## cms_staff_profiles

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `user_id` | INTEGER | yes | PK, FK → users.id |
| `team_type` | VARCHAR(20) | yes |  |
| `invitation_status` | VARCHAR(20) | yes |  |

## cms_workspaces

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `name` | VARCHAR(150) | yes |  |
| `team_type` | VARCHAR(20) | yes |  |
| `modules` | JSON | yes |  |
| `can_publish` | BOOLEAN | yes |  |
| `active` | BOOLEAN | yes |  |
| `version` | INTEGER | yes |  |

## daily_attempts

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `student_id` | INTEGER | yes | PK, FK → users.id |
| `day` | DATE | yes | PK, FK → daily_challenges.day |
| `grade` | INTEGER | yes | FK → daily_challenges.grade |
| `started` | TIMESTAMP WITH TIME ZONE | yes |  |
| `choice` | INTEGER | no |  |
| `earned` | INTEGER | yes |  |

## daily_challenges

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `grade` | INTEGER | yes | PK |
| `day` | DATE | yes | PK |
| `version` | INTEGER | yes |  |
| `scheduled` | BOOLEAN | yes |  |
| `question` | JSON | yes |  |

## lesson_progress

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `student_id` | INTEGER | yes | PK, FK → users.id |
| `lesson_id` | TEXT | yes | PK, FK → wemath_curriculum.lessons.id |
| `status` | VARCHAR(16) | yes |  |
| `last_activity` | VARCHAR(24) | yes |  |
| `started_at` | TIMESTAMP WITH TIME ZONE | yes |  |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes |  |
| `completed_at` | TIMESTAMP WITH TIME ZONE | no |  |

## notice_reads

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `viewer` | INTEGER | yes | PK, FK → users.id |
| `key` | VARCHAR(64) | yes | PK |
| `seen` | TIMESTAMP WITH TIME ZONE | yes |  |

## parent_children

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `child_id` | INTEGER | yes | PK, FK → users.id |
| `parent_id` | INTEGER | yes | FK → users.id |
| `slot` | INTEGER | yes |  |

## platform_competition_notifications

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `entry_id` | VARCHAR(80) | yes | FK → platform_entries.id |
| `user_id` | INTEGER | yes | FK → users.id |
| `email` | VARCHAR(255) | yes |  |
| `status` | VARCHAR(20) | yes |  |
| `error` | VARCHAR(500) | no |  |
| `attempted_at` | TIMESTAMP WITH TIME ZONE | no |  |

## platform_entries

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | VARCHAR(80) | yes | PK |
| `section` | VARCHAR(32) | yes |  |
| `category` | VARCHAR(32) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `summary` | VARCHAR(500) | yes |  |
| `body` | TEXT | yes |  |
| `source_url` | TEXT | no |  |
| `event_date` | DATE | no |  |
| `archived` | BOOLEAN | yes |  |
| `published` | BOOLEAN | yes |  |
| `is_demo` | BOOLEAN | yes |  |
| `activity` | JSON | no |  |
| `details` | JSON | no |  |
| `published_at` | TIMESTAMP WITH TIME ZONE | no |  |

## platform_teacher_documents

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `teacher_id` | INTEGER | yes | FK → users.id |
| `kind` | VARCHAR(16) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `grade` | INTEGER | yes |  |
| `book_id` | TEXT | no | FK → wemath_curriculum.books.id |
| `lesson_id` | TEXT | no | FK → wemath_curriculum.lessons.id |
| `content` | JSON | yes |  |
| `archived` | BOOLEAN | yes |  |
| `version` | INTEGER | yes |  |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## platform_teacher_profiles

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `user_id` | INTEGER | yes | PK, FK → users.id |
| `school` | VARCHAR(150) | no |  |
| `session_version` | INTEGER | yes |  |

## roles

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `name` | VARCHAR(50) | yes | UNIQUE |
| `description` | TEXT | no |  |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## security_recovery

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `user_id` | INTEGER | yes | PK, FK → users.id |
| `digest` | VARCHAR(64) | yes | UNIQUE |
| `until` | INTEGER | yes |  |
| `version` | INTEGER | yes |  |

## security_windows

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `key` | VARCHAR(64) | yes | PK |
| `until` | INTEGER | yes |  |
| `hits` | INTEGER | yes |  |

## student_profiles

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `user_id` | INTEGER | yes | PK, FK → users.id |
| `grade` | INTEGER | no |  |
| `track` | VARCHAR(150) | no |  |
| `identity_number` | VARCHAR(12) | no |  |
| `school` | VARCHAR(150) | no |  |
| `phone` | VARCHAR(20) | no |  |
| `directorate` | VARCHAR(150) | no |  |

## student_signals

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `learner` | INTEGER | yes | PK, FK → users.id |
| `version` | INTEGER | yes |  |
| `seen` | TIMESTAMP WITH TIME ZONE | yes |  |
| `expires` | TIMESTAMP WITH TIME ZONE | yes |  |

## studio_classes

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `owner` | INTEGER | yes | FK → users.id |
| `name` | VARCHAR(100) | yes |  |
| `book_id` | TEXT | yes | FK → wemath_curriculum.books.id |
| `code` | VARCHAR(16) | yes | UNIQUE |
| `taught` | JSON | yes |  |
| `archived` | BOOLEAN | yes |  |

## studio_members

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `room` | INTEGER | yes | PK, FK → studio_classes.id |
| `learner` | INTEGER | yes | PK, FK → users.id |
| `approved` | BOOLEAN | yes |  |
| `team` | VARCHAR(60) | yes |  |

## studio_recipients

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `task` | INTEGER | yes | PK, FK → studio_tasks.id |
| `learner` | INTEGER | yes | PK, FK → users.id |
| `revoked_at` | TIMESTAMP WITH TIME ZONE | no |  |
| `submitted` | TIMESTAMP WITH TIME ZONE | no |  |
| `result` | JSON | no |  |

## studio_tasks

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `room` | INTEGER | yes | FK → studio_classes.id |
| `lesson` | TEXT | yes | FK → wemath_curriculum.lessons.id |
| `activity` | VARCHAR(24) | yes |  |
| `resource_key` | VARCHAR(100) | yes |  |
| `revision` | VARCHAR(64) | yes |  |
| `title` | VARCHAR(180) | yes |  |
| `goal` | VARCHAR(500) | yes |  |
| `instructions` | VARCHAR(1000) | yes |  |
| `created` | TIMESTAMP WITH TIME ZONE | yes |  |
| `due` | DATE | yes |  |
| `cancelled` | BOOLEAN | yes |  |

## teacher_games

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `teacher_id` | INTEGER | yes | FK → users.id |
| `title` | VARCHAR(180) | yes |  |
| `grade` | INTEGER | yes |  |
| `book_id` | TEXT | no |  |
| `unit_id` | TEXT | no |  |
| `lesson_id` | TEXT | no |  |
| `game` | JSON | yes |  |
| `external_url` | VARCHAR(2000) | yes |  |
| `status` | VARCHAR(20) | yes |  |
| `version` | INTEGER | yes |  |
| `published_lesson_id` | TEXT | no | FK → wemath_curriculum.lessons.id |
| `published_payload` | JSON | no |  |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## user_roles

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `user_id` | INTEGER | yes | FK → users.id |
| `role_id` | INTEGER | yes | FK → roles.id |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## users

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | INTEGER | yes | PK |
| `username` | VARCHAR(32) | yes | UNIQUE |
| `token_version` | INTEGER | yes |  |
| `full_name` | VARCHAR(150) | yes |  |
| `email` | VARCHAR(255) | no | UNIQUE |
| `password_hash` | VARCHAR(255) | yes |  |
| `is_active` | BOOLEAN | yes |  |
| `is_verified` | BOOLEAN | yes |  |
| `created_at` | TIMESTAMP WITH TIME ZONE | yes |  |
| `updated_at` | TIMESTAMP WITH TIME ZONE | yes |  |

## wemath_curriculum.books

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | TEXT | yes | PK |
| `grade` | SMALLINT | yes |  |
| `semester` | SMALLINT | no |  |
| `period_label` | TEXT | yes |  |
| `classification_label` | TEXT | no |  |
| `title` | TEXT | yes |  |
| `source_url` | TEXT | yes |  |
| `catalog_urls` | JSON | yes |  |
| `source_sha256` | VARCHAR(64) | yes |  |
| `snapshot_date` | DATE | yes |  |

## wemath_curriculum.lessons

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | TEXT | yes | PK |
| `unit_id` | TEXT | yes | FK → wemath_curriculum.units.id |
| `position` | SMALLINT | yes |  |
| `title` | TEXT | yes |  |

## wemath_curriculum.units

| Column | PostgreSQL | Required (NOT NULL) | Key |
|---|---|---|---|
| `id` | TEXT | yes | PK |
| `book_id` | TEXT | yes | FK → wemath_curriculum.books.id |
| `number_in_book` | SMALLINT | yes |  |
| `position` | SMALLINT | yes |  |
| `title` | TEXT | yes |  |
