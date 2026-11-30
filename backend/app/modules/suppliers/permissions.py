from app.modules.master_data.service import RESOURCES
READ = RESOURCES['suppliers'].permission + ':read'
CREATE = RESOURCES['suppliers'].permission + ':create'
UPDATE = RESOURCES['suppliers'].permission + ':update'
