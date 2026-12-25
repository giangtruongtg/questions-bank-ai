package com.lms.auth_service.entity;

import java.io.Serializable;
import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.EmbeddedId;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;

@Entity
@Table(name = "user_subjects", schema = "auth")
public class UserSubjectEntity {

    @Embeddable
    public static class Id implements Serializable {
        @Column(name = "user_id")
        public String userId;

        @Column(name = "subject_code")
        public String subjectCode;

        public Id() {}

        public Id(String userId, String subjectCode) {
            this.userId = userId;
            this.subjectCode = subjectCode;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof Id other)) return false;
            return Objects.equals(userId, other.userId)
                    && Objects.equals(subjectCode, other.subjectCode);
        }

        @Override
        public int hashCode() {
            return Objects.hash(userId, subjectCode);
        }
    }

    @EmbeddedId
    public Id id;

    @Column(name = "assigned_by")
    public String assignedBy;

    public UserSubjectEntity() {}

    public UserSubjectEntity(String userId, String subjectCode, String assignedBy) {
        this.id = new Id(userId, subjectCode);
        this.assignedBy = assignedBy;
    }
}