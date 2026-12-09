-- Camera motion as a LufiHome alarm (issue #17). Run before deploying the code.

-- "poslední pohyb" under the picture: the last motion the camera reported
ALTER TABLE Cameras ADD COLUMN IF NOT EXISTS LastMotion DATETIME NULL DEFAULT NULL;

-- CameraLog also records camera offline / online now: UserName 'LufiHome',
-- Action 'offline' / 'online'; its columns already fit.
