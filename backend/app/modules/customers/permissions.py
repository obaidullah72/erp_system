from app.modules.master_data.service import RESOURCES
READ = RESOURCES['customers'].permission + ':read'
CREATE = RESOURCES['customers'].permission + ':create'
UPDATE = RESOURCES['customers'].permission + ':update'
