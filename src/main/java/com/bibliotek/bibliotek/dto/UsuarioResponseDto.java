package com.bibliotek.bibliotek.dto;

import com.bibliotek.bibliotek.model.Usuario;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;

import java.time.OffsetDateTime;
import java.util.UUID;

@Getter
@Builder
@AllArgsConstructor
public class UsuarioResponseDto {

    private UUID id;
    private String email;
    private String username;
    private Usuario.Rol rol;
    private OffsetDateTime createdAt;

    public static UsuarioResponseDto fromEntity(Usuario usuario) {
        return UsuarioResponseDto.builder()
                .id(usuario.getId())
                .email(usuario.getEmail())
                .username(usuario.getUsername())
                .rol(usuario.getRol())
                .createdAt(usuario.getCreatedAt())
                .build();
    }
}