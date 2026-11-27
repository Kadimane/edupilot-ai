import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { Classroom, Enrollment, Student } from "../types";
import { EmptyState, ErrorBlock, LoadingBlock } from "./Feedback";
import { Icon } from "./Icon";
import { PageIntro } from "./Approvals";

interface RecordsProps {
  token: string;
  schoolId: string;
}

function formatDate(value: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" }).format(
    new Date(`${value}T00:00:00`),
  );
}

export function Records({ token, schoolId }: RecordsProps) {
  const [students, setStudents] = useState<Student[]>([]);
  const [classes, setClasses] = useState<Classroom[]>([]);
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [studentRows, classRows, enrollmentRows] = await Promise.all([
        api.students(token, schoolId),
        api.classes(token, schoolId),
        api.enrollments(token, schoolId),
      ]);
      setStudents(studentRows);
      setClasses(classRows);
      setEnrollments(enrollmentRows);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "School records could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [schoolId, token]);

  useEffect(() => {
    // Fetch live school records when the directory mounts.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const filteredStudents = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    if (!term) return students;
    return students.filter(
      (student) =>
        student.display_name.toLocaleLowerCase().includes(term) ||
        student.student_identifier.toLocaleLowerCase().includes(term),
    );
  }, [search, students]);
  const selectedStudent = students.find((student) => student.id === selectedId) ?? null;

  return (
    <div className="page-stack">
      <PageIntro eyebrow="SCHOOL DIRECTORY" title="Students & classes" description="Explore the active student and class records available in your school." />
      {loading ? <LoadingBlock label="Loading student and class records…" /> : error ? (
        <ErrorBlock message={error} onRetry={() => { setError(null); setLoading(true); void load(); }} />
      ) : (
        <div className="records-layout">
          <section className="surface-card records-students">
            <div className="records-heading">
              <div><h2>Students</h2><span>{filteredStudents.length} records</span></div>
              <label className="search-field">
                <Icon name="search" />
                <span className="sr-only">Search students</span>
                <input
                  aria-label="Search students"
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search students"
                  type="search"
                  value={search}
                />
              </label>
            </div>
            {!filteredStudents.length ? (
              <EmptyState icon={<Icon name="users" />} title={search ? "No students found" : "No student records"}>
                {search ? "Try another name or student identifier." : "Active student records will appear here."}
              </EmptyState>
            ) : (
              <div className="student-list">
                {filteredStudents.map((student) => (
                  <button
                    aria-pressed={selectedId === student.id}
                    className={`student-row ${selectedId === student.id ? "selected" : ""}`}
                    key={student.id}
                    onClick={() => setSelectedId(student.id)}
                    type="button"
                  >
                    <span className="student-avatar">{student.display_name.trim().charAt(0).toUpperCase()}</span>
                    <span className="student-row-copy"><strong>{student.display_name}</strong><small>{student.student_identifier}</small></span>
                    <span className="student-row-count">{enrollments.filter((entry) => entry.student_id === student.id && entry.status === "active").length} active</span>
                    <Icon className="row-chevron" name="chevron" />
                  </button>
                ))}
              </div>
            )}
          </section>

          <div className="records-side">
            <section className="surface-card student-detail">
              {selectedStudent ? (
                <StudentDetails student={selectedStudent} classes={classes} enrollments={enrollments} />
              ) : (
                <EmptyState icon={<Icon name="users" />} title="Student details">
                  Select a student to view the record fields and enrollment history returned by the school API.
                </EmptyState>
              )}
            </section>
            <section className="surface-card class-card">
              <div className="records-heading"><div><h2>Classes</h2><span>{classes.length} active</span></div><span className="small-icon"><Icon name="school" /></span></div>
              {!classes.length ? (
                <p className="subtle-copy">No active classes are available.</p>
              ) : (
                <div className="class-list">
                  {classes.map((classroom) => {
                    const count = enrollments.filter(
                      (entry) => entry.class_id === classroom.id && entry.status === "active",
                    ).length;
                    return (
                      <div className="class-row" key={classroom.id}>
                        <span className="class-mark">{classroom.name.trim().charAt(0).toUpperCase()}</span>
                        <span><strong>{classroom.name}</strong><small>{classroom.class_identifier}</small></span>
                        <small className="class-count">{count} students</small>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}

function StudentDetails({
  student,
  classes,
  enrollments,
}: {
  student: Student;
  classes: Classroom[];
  enrollments: Enrollment[];
}) {
  const classById = new Map(classes.map((classroom) => [classroom.id, classroom]));
  const studentEnrollments = enrollments.filter((entry) => entry.student_id === student.id);
  return (
    <div className="student-detail-content">
      <span className="detail-avatar">{student.display_name.trim().charAt(0).toUpperCase()}</span>
      <span className="eyebrow">STUDENT RECORD</span>
      <h2>{student.display_name}</h2>
      <span className="status-pill status-active">Active</span>
      <dl className="detail-fields">
        <div><dt>Student identifier</dt><dd>{student.student_identifier}</dd></div>
        <div><dt>Record ID</dt><dd className="break-id">{student.id}</dd></div>
      </dl>
      <div className="enrollment-section">
        <h3>Enrollment history <span>{studentEnrollments.length}</span></h3>
        {!studentEnrollments.length ? (
          <p className="subtle-copy">No enrollment records are available.</p>
        ) : (
          <div className="enrollment-list">
            {studentEnrollments.map((enrollment) => {
              const classroom = classById.get(enrollment.class_id);
              return (
                <div className="enrollment-row" key={enrollment.id}>
                  <span className={`enrollment-status-dot status-dot-${enrollment.status}`} />
                  <span><strong>{classroom?.name ?? `Class ${enrollment.class_id.slice(0, 8)}`}</strong><small>{formatDate(enrollment.start_date)} – {formatDate(enrollment.end_date)}</small></span>
                  <span className={`status-pill status-${enrollment.status}`}>{enrollment.status}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
