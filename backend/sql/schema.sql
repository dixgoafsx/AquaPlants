-- Esquema relacional PostgreSQL (la aplicación puede crear tablas en desarrollo).
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE roles (id SERIAL PRIMARY KEY, name VARCHAR(32) NOT NULL UNIQUE);
CREATE TABLE permissions (id SERIAL PRIMARY KEY, name VARCHAR(80) NOT NULL UNIQUE);
CREATE TABLE role_permissions (
  role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
  PRIMARY KEY (role_id, permission_id)
);
CREATE TABLE users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), name VARCHAR(120) NOT NULL DEFAULT 'Usuario',
  email VARCHAR(254) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL, role_id INTEGER NOT NULL REFERENCES roles(id),
  failed_login_attempts INTEGER NOT NULL DEFAULT 0, locked_until TIMESTAMPTZ,
  active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE user_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_jti VARCHAR(64) NOT NULL UNIQUE, expires_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ
);
CREATE TABLE password_recoveries (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash VARCHAR(64) NOT NULL UNIQUE, expires_at TIMESTAMPTZ NOT NULL, used_at TIMESTAMPTZ
);
CREATE TABLE installations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), name VARCHAR(120) NOT NULL,
  location VARCHAR(255), active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE crops (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  installation_id UUID NOT NULL REFERENCES installations(id),
  name VARCHAR(120) NOT NULL, species VARCHAR(120),
  production_phase VARCHAR(32) NOT NULL DEFAULT 'germination'
    CHECK (production_phase IN ('germination', 'growing', 'ready_for_harvest', 'packed', 'in_transit', 'delivered')),
  available_quantity NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (available_quantity >= 0),
  quantity_unit VARCHAR(16) NOT NULL DEFAULT 'kg',
  health_status VARCHAR(16) NOT NULL DEFAULT 'good'
    CHECK (health_status IN ('good', 'warning', 'critical')),
  estimated_availability DATE,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE user_crops (
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  crop_id UUID NOT NULL REFERENCES crops(id) ON DELETE CASCADE, PRIMARY KEY (user_id, crop_id)
);
CREATE TABLE customer_orders (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customer_id UUID NOT NULL REFERENCES users(id),
  product_name VARCHAR(120) NOT NULL, quantity NUMERIC(12,3) NOT NULL CHECK (quantity > 0),
  quantity_unit VARCHAR(16) NOT NULL DEFAULT 'kg',
  delivery_address VARCHAR(255) NOT NULL, notes TEXT,
  status VARCHAR(20) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'processing', 'shipped', 'delivered', 'cancelled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE customer_allocations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customer_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  crop_id UUID NOT NULL REFERENCES crops(id),
  order_id UUID REFERENCES customer_orders(id) ON DELETE SET NULL,
  quantity NUMERIC(12,3) NOT NULL CHECK (quantity > 0),
  status VARCHAR(20) NOT NULL DEFAULT 'reserved'
    CHECK (status IN ('reserved', 'preparing', 'shipped', 'delivered', 'cancelled')),
  estimated_delivery DATE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE devices (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), installation_id UUID NOT NULL REFERENCES installations(id),
  name VARCHAR(120) NOT NULL, api_key_hash VARCHAR(64) NOT NULL UNIQUE,
  active BOOLEAN NOT NULL DEFAULT TRUE, status VARCHAR(16) NOT NULL DEFAULT 'offline',
  last_seen_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE sensors (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), device_id UUID NOT NULL REFERENCES devices(id),
  crop_id UUID NOT NULL REFERENCES crops(id), variable VARCHAR(40) NOT NULL,
  unit VARCHAR(24) NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE threshold_rules (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), crop_id UUID NOT NULL REFERENCES crops(id) ON DELETE CASCADE,
  variable VARCHAR(40) NOT NULL, minimum DOUBLE PRECISION NOT NULL, maximum DOUBLE PRECISION NOT NULL,
  active BOOLEAN NOT NULL DEFAULT TRUE, CONSTRAINT ck_threshold_range CHECK (minimum < maximum)
);
CREATE TABLE alerts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), crop_id UUID NOT NULL REFERENCES crops(id),
  sensor_id UUID NOT NULL REFERENCES sensors(id), measurement_id VARCHAR(64) NOT NULL,
  variable VARCHAR(40) NOT NULL, value DOUBLE PRECISION NOT NULL,
  severity VARCHAR(16) NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'pending',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), acknowledged_at TIMESTAMPTZ,
  acknowledged_by UUID REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE alert_notifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), alert_id UUID NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE, notified_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_sensors_crop ON sensors(crop_id);
CREATE INDEX ix_devices_last_seen ON devices(last_seen_at);
CREATE INDEX ix_alerts_active ON alerts(status, created_at DESC);
CREATE INDEX ix_customer_orders_owner_created ON customer_orders(customer_id, created_at);
CREATE INDEX ix_customer_allocations_owner ON customer_allocations(customer_id);
CREATE INDEX ix_customer_allocations_crop ON customer_allocations(crop_id);
CREATE UNIQUE INDEX uq_active_threshold_crop_variable
  ON threshold_rules(crop_id, variable) WHERE active;
CREATE UNIQUE INDEX uq_pending_alert_sensor_variable
  ON alerts(sensor_id, variable) WHERE status = 'pending';
