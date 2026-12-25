package com.lms.auth_service.repository;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.transaction.annotation.Transactional;

import com.lms.auth_service.entity.UserSubjectEntity;

public interface UserSubjectRepository extends JpaRepository<UserSubjectEntity, UserSubjectEntity.Id> {
    List<UserSubjectEntity> findByIdUserId(String userId);

    @Transactional
    void deleteByIdUserId(String userId);
}