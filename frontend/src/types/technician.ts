/**
 * Technician profile, skills, availability, assignment, and appointment types.
 */

export type EmploymentStatus = "ACTIVE" | "INACTIVE" | "ON_LEAVE";

export type AssignmentRole = "PRIMARY" | "ASSISTANT";

export type AssignmentStatus = "ACTIVE" | "COMPLETED" | "CANCELLED";

export type SkillProficiencyLevel =
  | "BEGINNER"
  | "INTERMEDIATE"
  | "ADVANCED"
  | "EXPERT";

export type VisitStatus =
  | "SCHEDULED"
  | "CONFIRMED"
  | "IN_PROGRESS"
  | "COMPLETED"
  | "CANCELLED"
  | "MISSED";

export type CustomerConfirmationStatus =
  | "PENDING"
  | "CONFIRMED"
  | "DECLINED"
  | "NOT_REQUIRED";

export interface Technician {
  technician_id: string;
  user_id: string;
  employee_code: string;
  employment_status: EmploymentStatus;
  joined_at?: string | null;
}

export interface Skill {
  skill_id: string;
  skill_name: string;
  description?: string | null;
}

export interface TechnicianSkill {
  technician_id: string;
  skill_id: string;
  proficiency_level: SkillProficiencyLevel;
}

export interface TechnicianAvailability {
  availability_id: string;
  technician_id: string;
  day_of_week: number;
  start_time: string;
  end_time: string;
  effective_from: string;
  effective_to?: string | null;
}

export interface TechnicianAssignment {
  assignment_id: string;
  job_id: string;
  technician_id: string;
  assigned_by_user_id: string;
  assignment_role: AssignmentRole;
  assignment_status: AssignmentStatus;
  assigned_at: string;
  unassigned_at?: string | null;
}

export interface Appointment {
  appointment_id: string;
  job_id: string;
  technician_id: string;
  scheduled_by_user_id: string;
  scheduled_start: string;
  scheduled_end: string;
  actual_start?: string | null;
  actual_end?: string | null;
  visit_status: VisitStatus;
  customer_confirmation_status: CustomerConfirmationStatus;
  outcome_notes?: string | null;
}
