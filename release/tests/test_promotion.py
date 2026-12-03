"""Transport identity and rejection tests; no Docker or network required."""
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import shutil
import zipfile
from pathlib import Path

import support
import promotion


class PromotionTransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = {'commit': 'a'*40, 'tree': 'b'*40, 'fingerprint': 'c'*64, 'fileCount': 251}
        self.run = {'id': 7, 'run_attempt': 2}
        self.config = b'{"architecture":"amd64","os":"linux"}'
        self.digest = hashlib.sha256(self.config).hexdigest()
        self.image_id = 'sha256:' + self.digest
        self.tag = promotion.promotion_tag(self.source['commit'], 7, 2)

    def make_image(self, tag=None, config=None, extra=None):
        archive = self.root / promotion.ARCHIVE
        name = 'blobs/sha256/' + self.digest
        layer = 'blobs/sha256/' + 'd'*64
        entries = {
            name: self.config if config is None else config,
            layer: b'layer',
            'manifest.json': json.dumps([{'Config': name, 'RepoTags': [tag or self.tag],
                                         'Layers': [layer]}]).encode(),
        }
        if extra:
            entries.update(extra)
        with tarfile.open(archive, 'w:gz') as out:
            for path, data in entries.items():
                entry = tarfile.TarInfo(path)
                entry.size = len(data)
                out.addfile(entry, io.BytesIO(data))
        return archive

    def test_exact_transport_image(self):
        promotion.archive_identity(self.make_image(), self.tag, self.image_id)

    def test_wrong_tag_or_config(self):
        for kwargs in ({'tag': 'other:latest'}, {'config': b'wrong'}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                promotion.archive_identity(self.make_image(**kwargs), self.tag, self.image_id)

    def test_unsafe_path(self):
        with self.assertRaises(ValueError):
            promotion.archive_identity(self.make_image(extra={'../escape': b'bad'}), self.tag, self.image_id)

    def test_zip_digest_and_entry_allowlist(self):
        image = self.make_image()
        bundle = self.root / 'artifact.zip'
        with zipfile.ZipFile(bundle, 'w') as z:
            z.write(image, promotion.ARCHIVE)
            z.writestr(promotion.META, '{}')
        out = self.root / 'out'
        out.mkdir()
        with self.assertRaises(ValueError):
            promotion.unpack_transport(bundle, 'sha256:'+'0'*64, out)
        promotion.unpack_transport(bundle, 'sha256:'+promotion.file_digest(bundle), out)
        self.assertEqual(promotion.file_digest(image), promotion.file_digest(out/promotion.ARCHIVE))
        with zipfile.ZipFile(bundle, 'a') as z:
            z.writestr('unexpected', 'bad')
        with self.assertRaises(ValueError):
            promotion.unpack_transport(bundle, 'sha256:'+promotion.file_digest(bundle), out)

    def test_run_and_archive_binding(self):
        image = self.make_image()
        metadata = {'version': 1, 'repository': promotion.eb.REPOSITORY, 'source': self.source,
                    'runId': 7, 'runAttempt': 2, 'event': 'push', 'imageId': self.image_id,
                    'tag': self.tag, 'imageReportSha256': 'e'*64,
                    'archiveSha256': promotion.file_digest(image), 'archiveBytes': image.stat().st_size}
        p = self.root / promotion.META
        p.write_text(json.dumps(metadata))
        promotion.check_transport(self.root, self.source, self.run, 'e'*64, self.image_id)
        for key, value in (('event', 'pull_request'), ('runAttempt', 1), ('archiveSha256', '0'*64)):
            p.write_text(json.dumps(dict(metadata, **{key: value})))
            with self.assertRaises(ValueError):
                promotion.check_transport(self.root, self.source, self.run, 'e'*64, self.image_id)

    def test_loaded_oci_manifest_id_requires_exact_config_and_layers(self):
        layers = ['sha256:'+'e'*64]
        self.config = json.dumps({'architecture':'amd64','os':'linux',
                                  'rootfs':{'type':'layers','diff_ids':layers}}).encode()
        self.digest = hashlib.sha256(self.config).hexdigest()
        self.image_id = 'sha256:' + self.digest
        original = self.make_image()
        local_id = 'sha256:'+'f'*64
        row = {'Id':local_id, 'Descriptor':{'digest':local_id,
               'mediaType':'application/vnd.oci.image.manifest.v1+json'},
               'RootFS':{'Layers':layers}}
        metadata = {'tag':self.tag,'imageId':self.image_id,'source':self.source}
        report = {'imageId':self.image_id,'platform':'linux/amd64','packages':[]}
        def save(args, **kwargs):
            shutil.copyfile(original, args[args.index('-o')+1])
        with patch.object(promotion.eb,'execute',side_effect=lambda *args: json.dumps([row]).encode()), \
             patch.object(promotion.subprocess,'run',side_effect=save), \
             patch.object(promotion.check_image,'check',return_value=dict(report,imageId=local_id)):
            self.assertEqual(promotion.verify_loaded_image(self.root,self.root,metadata,report),local_id)
            for wrong in ('descriptor','layers','report','archive'):
                with self.subTest(wrong=wrong):
                    if wrong == 'descriptor':
                        row['Descriptor']['digest'] = 'sha256:'+'0'*64
                    elif wrong == 'layers':
                        row['RootFS']['Layers'] = ['sha256:'+'0'*64]
                    elif wrong == 'report':
                        promotion.check_image.check.return_value = dict(report,imageId=local_id,packages=[{'name':'wrong'}])
                    else:
                        # Original config bytes stay verified; only local save is changed.
                        invalid = self.root/'bad.tar'
                        with tarfile.open(invalid,'w') as out:
                            payload=b'[]'
                            item=tarfile.TarInfo('manifest.json');item.size=len(payload)
                            out.addfile(item,io.BytesIO(payload))
                        promotion.subprocess.run.side_effect=lambda args,**kwargs: shutil.copyfile(invalid,args[args.index('-o')+1])
                    with self.assertRaises(ValueError):
                        promotion.verify_loaded_image(self.root,self.root,metadata,report)
                    row['Descriptor']['digest'] = local_id
                    row['RootFS']['Layers'] = layers
                    promotion.eb.execute.return_value = json.dumps([row]).encode()
                    promotion.check_image.check.return_value = dict(report,imageId=local_id)
