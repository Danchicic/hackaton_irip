/**
 * Черновик задания: общее для мастера (экраны 2–5) и редактирования (6а).
 * API черновика, форма основных данных, методичка, диалоги требований и вопросов,
 * генерация вопросов через AssignmentAgent.
 */
export {
  teachingLoadQuery,
  fileLimitsQuery,
  draftQuery,
  draftChatQuery,
  uploadMethodology,
  uploadTemplate,
  useDraftMutations,
  refreshAfterDraftClosed,
  type AssignmentDraft,
  type Requirement,
  type Question,
  type QuestionKind,
  type SubmissionFormat,
  type FeedbackMode,
  type LockableField,
  type FileInfo,
  type TeachingLoad,
  type DraftPatch,
} from "./api/draft-api";
export {
  basicsSchema,
  basicsToApi,
  draftToBasics,
  EMPTY_BASICS,
  BASICS_FIELD_MAP,
  BASICS_FIELDS,
  DRAFT_ERROR_MESSAGES,
  SUBMISSION_FORMAT_LABELS,
  FEEDBACK_MODE_LABELS,
  type BasicsValues,
} from "./model/basics-schema";
export { useQuestionGeneration } from "./model/use-question-generation";
export { BasicsFields } from "./ui/basics-fields";
export { MethodologyField, checkFile } from "./ui/methodology-field";
export { TemplateField } from "./ui/template-field";
export { RequirementDialog, ordinalPosition } from "./ui/requirement-dialog";
export { QuestionDialog, type QuestionPayload } from "./ui/question-dialog";
export { ClosedOptions } from "./ui/closed-options";
