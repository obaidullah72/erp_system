from app.modules.master_data.service import RESOURCES
READ = RESOURCES['products'].permission + ':read'
CREATE = RESOURCES['products'].permission + ':create'
UPDATE = RESOURCES['products'].permission + ':update'
