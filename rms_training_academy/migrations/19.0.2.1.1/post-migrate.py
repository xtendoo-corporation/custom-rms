from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Vídeos ya subidos: tipo según la extensión (video/mp4, video/webm)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    lessons = env["rms.training.lesson"].with_context(active_test=False).search([("video_filename", "!=", False)])
    lessons._rms_fix_video_mimetype()
