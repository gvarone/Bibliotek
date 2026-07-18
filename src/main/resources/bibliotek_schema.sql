
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================
-- USUARIO 
-- ============================================================

CREATE TABLE usuario (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR NOT NULL,
    username        VARCHAR  NOT NULL,
    password_hash   VARCHAR NOT NULL,
    rol             VARCHAR(20)  NOT NULL DEFAULT 'CLIENTE',
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT uq_usuario_email UNIQUE (email),
    CONSTRAINT uq_usuario_username UNIQUE (username),
    CONSTRAINT ck_usuario_rol CHECK (rol IN ('CLIENTE', 'ADMIN'))
);

-- ============================================================
-- LIBRO (cache local de datos externos, ej. Open Library)
-- ============================================================
CREATE TABLE libro (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_id       VARCHAR(100),
    isbn              VARCHAR(20),
    titulo            VARCHAR NOT NULL,
    autor             VARCHAR,
    portada_url       TEXT,
    sinopsis          TEXT,
    anio_publicacion  INT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_libro_external_id UNIQUE (external_id)
);

CREATE INDEX idx_libro_titulo ON libro USING gin (to_tsvector('spanish', titulo));
CREATE INDEX idx_libro_autor  ON libro (autor);
CREATE INDEX idx_libro_isbn   ON libro (isbn);

-- ============================================================
-- RESEÑA (única por usuario + libro)
-- ============================================================
CREATE TABLE resena (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id          UUID NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    libro_id            UUID NOT NULL REFERENCES libro(id) ON DELETE CASCADE,
    calificacion        SMALLINT NOT NULL,
    comentario          TEXT,
    contiene_spoiler    BOOLEAN NOT NULL DEFAULT false,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_resena_usuario_libro UNIQUE (usuario_id, libro_id),
    CONSTRAINT ck_resena_calificacion CHECK (calificacion BETWEEN 1 AND 5)
);

CREATE INDEX idx_resena_libro   ON resena (libro_id);
CREATE INDEX idx_resena_usuario ON resena (usuario_id);

-- ============================================================
-- ESTADO_LECTURA (diario: leyendo / leído / quiero leer)
-- ============================================================
CREATE TABLE estado_lectura (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id      UUID NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    libro_id        UUID NOT NULL REFERENCES libro(id) ON DELETE CASCADE,
    estado          VARCHAR NOT NULL,
    fecha_inicio    DATE,
    fecha_fin       DATE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_estado_usuario_libro UNIQUE (usuario_id, libro_id),
    CONSTRAINT ck_estado_valor CHECK (estado IN ('QUIERO_LEER', 'LEYENDO', 'LEIDO', 'ABANDONADO')),
    CONSTRAINT ck_estado_fechas CHECK (fecha_fin IS NULL OR fecha_inicio IS NULL OR fecha_fin >= fecha_inicio)
);

CREATE INDEX idx_estado_usuario ON estado_lectura (usuario_id);
CREATE INDEX idx_estado_libro   ON estado_lectura (libro_id);

-- ============================================================
-- LISTA (colecciones custom del usuario)
-- ============================================================
CREATE TABLE lista (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id      UUID NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    nombre          VARCHAR(150) NOT NULL,
    descripcion     TEXT,
    es_publica      BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_lista_usuario ON lista (usuario_id);

-- Tabla intermedia: relación muchos-a-muchos Lista <-> Libro
CREATE TABLE lista_libro (
    lista_id        UUID NOT NULL REFERENCES lista(id) ON DELETE CASCADE,
    libro_id        UUID NOT NULL REFERENCES libro(id) ON DELETE CASCADE,
    orden           INT,
    added_at        TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (lista_id, libro_id)
);

-- ============================================================
-- like (sobre reseñas)
-- ============================================================
CREATE TABLE "like" (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id      UUID NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    resena_id       UUID NOT NULL REFERENCES resena(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_like_usuario_resena UNIQUE (usuario_id, resena_id)
);

CREATE INDEX idx_like_resena ON "like" (resena_id);

-- ============================================================
-- SEGUIMIENTO (relación reflexiva usuario -> usuario)
-- ============================================================
CREATE TABLE seguimiento (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seguidor_id     UUID NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    seguido_id      UUID NOT NULL REFERENCES usuario(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_seguimiento UNIQUE (seguidor_id, seguido_id),
    CONSTRAINT ck_seguimiento_no_self CHECK (seguidor_id <> seguido_id)
);

CREATE INDEX idx_seguimiento_seguidor ON seguimiento (seguidor_id);
CREATE INDEX idx_seguimiento_seguido  ON seguimiento (seguido_id);

-- ============================================================
-- Trigger genérico para actualizar updated_at automáticamente
-- ============================================================
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_usuario_updated_at
    BEFORE UPDATE ON usuario
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_libro_updated_at
    BEFORE UPDATE ON libro
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_resena_updated_at
    BEFORE UPDATE ON resena
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_estado_lectura_updated_at
    BEFORE UPDATE ON estado_lectura
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_lista_updated_at
    BEFORE UPDATE ON lista
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
