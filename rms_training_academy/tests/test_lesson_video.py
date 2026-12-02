import base64

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestLessonVideo(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.path = cls.env['rms.training.path'].create({'name': 'Vídeo'})
        cls.lesson = cls.env['rms.training.lesson'].create({
            'name': 'Lección con vídeo', 'path_id': cls.path.id,
        })
        cls.internal = new_test_user(cls.env, login='video_internal', groups='base.group_user')
        cls.portal = new_test_user(cls.env, login='video_portal', groups='base.group_portal')

    def test_video_and_presence(self):
        self.assertFalse(self.lesson.has_video)
        self.lesson._rms_set_video('prueba.mp4', b'fake mp4')
        self.assertTrue(self.lesson.has_video)
        self.assertIn('<video', self.lesson.video_html)
        self.assertIn('/web/content/rms.training.lesson/%s/video_file?filename=prueba.mp4' % self.lesson.id,
                      self.lesson.video_html)
        self.lesson.write({'video_file': False, 'video_filename': False})
        self.assertFalse(self.lesson.has_video)
        self.assertFalse(self.lesson.video_html)
        self.lesson.video_url = 'https://example.com/video'
        self.assertTrue(self.lesson.has_video)
        self.lesson.video_url = False
        self.assertFalse(self.lesson.has_video)

    def test_invalid_filename(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.lesson._rms_set_video('prueba.avi', b'fake video')

    def test_video_access_follows_lesson_access(self):
        self.lesson._rms_set_video('prueba.mp4', b'fake mp4')
        self.assertEqual(self.lesson.with_user(self.internal).video_file, base64.b64encode(b'fake mp4'))
        with self.assertRaises(AccessError):
            self.lesson.with_user(self.portal).read(['video_file'])

    def test_video_mimetype_follows_extension(self):
        """Safari no reproduce application/octet-stream: el tipo sale de la extensión."""
        Attachment = self.env['ir.attachment'].sudo()

        def mimetype():
            return Attachment.search([('res_model', '=', 'rms.training.lesson'), ('res_id', '=', self.lesson.id),
                                      ('res_field', '=', 'video_file')]).mimetype

        self.lesson._rms_set_video('formacion.mp4', b'\x00\x00\x00\x18ftypmp42 contenido de prueba')
        self.assertEqual(mimetype(), 'video/mp4')
        self.lesson._rms_set_video('formacion.webm', b'\x1aE\xdf\xa3 contenido de prueba')
        self.assertEqual(mimetype(), 'video/webm')
