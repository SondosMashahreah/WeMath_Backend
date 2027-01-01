# مرجع العمليات

156 عملية على 141 مسارًا. [التعريف الكامل](openapi.json)

المصادقة هنا كما يصفها OpenAPI. الرمز — يعني أن المخطط لم يعلن آلية. قد يكون التحقق اختياريًا أو داخل الدالة. راجع التبعيات والملكية قبل منح الوصول. رموز الأخطاء الإضافية موضحة في [دليل الربط](API.md).

| Method | Path | Operation | Auth | Body | Responses |
|---|---|---|---|---|---|
| GET | `/` | Root | — | — | 200, 422, 500, 503 |
| POST | `/api/ai/chat` | Chat With Ai | HTTPBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/ai/parent/chat` | Parent Chat | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/ai/student/chat` | Student Chat | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/ai/student/exam` | Exam Status | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/ai/teacher/chat` | Teacher Chat | HTTPBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/auth/login` | Login | — | application/json | 200, 422, 500, 503 |
| POST | `/api/auth/logout` | Logout | OAuth2PasswordBearer | — | 204, 422, 500, 503 |
| GET | `/api/auth/me` | Me | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PUT | `/api/auth/me/password` | Change Password | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| PATCH | `/api/auth/me/profile` | Complete Legacy Profile | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/auth/recover` | Redeem | — | application/json | 204, 422, 500, 503 |
| POST | `/api/auth/register` | Register | — | application/json | 201, 422, 500, 503 |
| POST | `/api/auth/token` | Swagger Login | — | application/x-www-form-urlencoded | 200, 422, 500, 503 |
| GET | `/api/cms/accounts` | Accounts | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PATCH | `/api/cms/accounts/{uid}` | Edit | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/accounts/{uid}/classes` | Classes | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PUT | `/api/cms/accounts/{uid}/parent` | Transfer | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/cms/accounts/{uid}/recovery` | Issue | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/assistant-materials` | Assistant Materials | — | — | 200, 422, 500, 503 |
| GET | `/api/cms/audit` | Audit Log | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/competitions/events` | Staff Events | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/content` | List Content | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/content` | Create Content | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| GET | `/api/cms/content/{cid}/papers` | Papers | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/content/{cid}/papers` | Mark | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/cms/content/{cid}/release` | Schedule | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/content/{cid}/timeline` | Timeline | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/content/{cid}/timeline/{version}` | Retrieve | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/content/{cid}/word` | Export Word | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/content/{content_id}` | Get Content | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PUT | `/api/cms/content/{content_id}` | Edit Content | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/cms/content/{content_id}/status` | Transition | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/coverage` | Coverage | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/coverage` | Assign | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/exams/bank` | List Bank | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/exams/bank` | Save Bank | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| PATCH | `/api/cms/exams/bank/{item_id}` | Archive Bank | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/cms/exams/generate` | Generate Questions | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/cms/exams/import-word` | Import Word | OAuth2PasswordBearer | application/vnd.openxmlformats-officedocument.wordprocessingml.document | 200, 422, 500, 503 |
| POST | `/api/cms/import` | Import Batch | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| GET | `/api/cms/legacy` | Legacy | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/legacy/adopt` | Adopt | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| POST | `/api/cms/main-workspace` | Main Workspace | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/me` | Me | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/media` | Upload | OAuth2PasswordBearer | application/octet-stream | 201, 422, 500, 503 |
| GET | `/api/cms/media/{asset_id}` | Private Media | OAuth2PasswordBearer | — | 200, 422, 500, 503, 206, 416 |
| GET | `/api/cms/observability` | Overview | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/overview` | Overview | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/r2/start` | Start | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/r2/usage` | Usage | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| DELETE | `/api/cms/r2/{uid}` | Cancel | OAuth2PasswordBearer | — | 204, 422, 500, 503 |
| POST | `/api/cms/r2/{uid}/complete` | Complete | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/r2/{uid}/part/{number}` | Sign | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/similar` | Similar | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/staff` | List Staff | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/staff` | Create Staff | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| PATCH | `/api/cms/staff/{staff_id}` | Update Staff | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/teacher-games` | Review List | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/teacher-games/{game_id}/status` | Review | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/teacher-history` | History | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PATCH | `/api/cms/teacher-history` | Availability | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/cms/templates/{module}` | Template | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/cms/workshops/calendar` | Staff Calendar | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/cms/workspaces` | Create Workspace | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| PUT | `/api/cms/workspaces/{workspace_id}` | Edit Workspace | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/curriculum/books` | List Books | — | — | 200, 422, 500, 503 |
| GET | `/api/curriculum/books/{book_id}` | Get Book | — | — | 200, 422, 500, 503 |
| GET | `/api/curriculum/catalog` | Get Catalog | — | — | 200, 422, 500, 503 |
| GET | `/api/curriculum/grades` | List Grades | — | — | 200, 422, 500, 503 |
| GET | `/api/daily/calendar` | Get Calendar | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PUT | `/api/daily/calendar` | Save Calendar | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/daily/start` | Start | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/daily/submit` | Submit | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/daily/today` | Today | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/db-health` | Database readiness | — | — | 200, 422, 500, 503 |
| GET | `/api/health` | Liveness without dependencies | — | — | 200, 422, 500, 503 |
| GET | `/api/insights/children/{uid}` | Child Report | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/insights/children/{uid}/read` | Mark Child | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/insights/presence` | Presence | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/insights/signal` | Heartbeat | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/insights/student` | Personal | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/insights/student/read` | Mark Personal | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/insights/teacher` | Staff | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/insights/teacher/read` | Mark Staff | HTTPBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/learning/activities/dashboard` | Dashboard | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/learning/activities/history` | History | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/learning/activities/recent` | Recent | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/learning/activities/start` | Start | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| PUT | `/api/learning/activities/{attempt_id}` | Save | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/learning/lessons/{lesson_id}` | Resources | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PUT | `/api/learning/lessons/{lesson_id}/progress` | Update Progress | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/learning/progress` | Progress | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/media/{asset_id}` | Public Media | — | — | 200, 422, 500, 503, 206, 416 |
| POST | `/api/ops/client/{kind}` | Browser Signal | — | — | 204, 422, 500, 503 |
| GET | `/api/parents/children` | Children | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/parents/children` | Create Child | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| POST | `/api/parents/children/link` | Link Child | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| PUT | `/api/parents/children/link` | Ensure Link | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| PATCH | `/api/parents/children/{child_id}` | Edit Child | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/parents/children/{child_id}/learning` | Learning Report | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| PUT | `/api/parents/children/{child_id}/password` | Reset Password | OAuth2PasswordBearer | application/json | 204, 422, 500, 503 |
| GET | `/api/parents/children/{child_id}/progress` | Child Progress | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/parents/children/{child_id}/results` | Child Results | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/platform/assistant` | Ask | — | application/json | 200, 422, 500, 503 |
| POST | `/api/platform/competitions` | Publish Competition | OAuth2PasswordBearer | application/json | 201, 422, 500, 503 |
| GET | `/api/platform/competitions/calendar` | Competition Calendar | — | — | 200, 422, 500, 503 |
| GET | `/api/platform/competitions/events` | Public Events | — | — | 200, 422, 500, 503 |
| GET | `/api/platform/competitions/guides` | Competition Guides | — | — | 200, 422, 500, 503 |
| GET | `/api/platform/entries` | Entries | — | — | 200, 422, 500, 503 |
| GET | `/api/platform/entries/{entry_id}` | Entry | — | — | 200, 422, 500, 503 |
| GET | `/api/platform/sections` | Sections | — | — | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/documents` | Documents | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/documents` | Create Document | HTTPBearer | application/json | 201, 422, 500, 503 |
| GET | `/api/platform/teachers/documents/{document_id}` | Document | HTTPBearer | — | 200, 422, 500, 503 |
| PUT | `/api/platform/teachers/documents/{document_id}` | Update Document | HTTPBearer | application/json | 200, 422, 500, 503 |
| PATCH | `/api/platform/teachers/documents/{document_id}/archive` | Archive | HTTPBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/game-bank` | Bank | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/game-generate` | Generate Game | HTTPBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/game-sources` | Sources | HTTPBearer | — | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/games` | Games | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/games` | Create | HTTPBearer | application/json | 201, 422, 500, 503 |
| GET | `/api/platform/teachers/games/{game_id}` | Get | HTTPBearer | — | 200, 422, 500, 503 |
| PUT | `/api/platform/teachers/games/{game_id}` | Edit | HTTPBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/games/{game_id}/status` | Change | HTTPBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/lesson-media/{asset_id}` | Lesson Media | HTTPBearer | — | 200, 422, 500, 503, 206, 416 |
| GET | `/api/platform/teachers/lessons/{lesson_id}/resources` | Teacher Lesson Resources | HTTPBearer | — | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/library` | Library | HTTPBearer | — | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/library/{entry_id}` | Library Entry | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/login` | Login | — | application/json | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/logout` | Logout | HTTPBearer | — | 200, 422, 500, 503 |
| GET | `/api/platform/teachers/me` | Me | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/platform/teachers/register` | Register | — | application/json | 201, 422, 500, 503 |
| GET | `/api/platform/workshops/calendar` | Public Calendar | — | — | 200, 422, 500, 503 |
| POST | `/api/privacy/cancel` | Cancel | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/privacy/deletion` | Request Deletion | HTTPBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/privacy/export` | Export | HTTPBearer | application/json | 200, 422, 500, 503 |
| PUT | `/api/privacy/mail` | Mail | HTTPBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/privacy/me` | Me | HTTPBearer | — | 200, 422, 500, 503 |
| GET | `/api/privacy/policy` | Policy | — | — | 200, 422, 500, 503 |
| GET | `/api/privacy/requests` | Queue | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/privacy/requests/{request_id}` | Decide | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/studio/children/{child_id}` | Family | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/studio/classes` | Classes | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/studio/classes` | Create | HTTPBearer | application/json | 201, 422, 500, 503 |
| GET | `/api/studio/classes/{key}` | Detail | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/studio/classes/{key}/cancel/{task_id}` | Cancel | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/studio/classes/{key}/manage` | Manage | HTTPBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/studio/classes/{key}/preview` | Preview | HTTPBearer | — | 200, 422, 500, 503 |
| POST | `/api/studio/classes/{key}/tasks` | Assign | HTTPBearer | application/json | 201, 422, 500, 503 |
| POST | `/api/studio/join/{step}` | Join | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| POST | `/api/studio/leave/{key}` | Leave | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/studio/mine` | Mine | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| POST | `/api/studio/submit/{task_id}` | Submit | OAuth2PasswordBearer | application/json | 200, 422, 500, 503 |
| GET | `/api/users/admin-area` | Admin Area | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
| GET | `/api/users/student-area` | Student Area | OAuth2PasswordBearer | — | 200, 422, 500, 503 |
