"""Synthetic local application and database benchmark, without network latency."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from statistics import median
from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient
from .models import Product, Category


@skipUnlessDBFeature('has_select_for_update')
class CatalogCapacity(TransactionTestCase):
    def test_mixed_reads(self):
        category = Category.objects.create(name='Clay')
        Product.objects.bulk_create([Product(name=f'Bowl {i}', slug=f'bowl-{i}', price=200,
            stock=4, category=category) for i in range(60)])
        def worker(i):
            client = APIClient(REMOTE_ADDR=f'192.0.2.{100+i}')
            samples = []
            try:
                for j in range(20):
                    start = perf_counter()
                    result = client.get('/api/products/' if j % 2 else '/api/delivery-check/?pincode=110001')
                    samples.append(((perf_counter()-start)*1000, result.status_code))
            finally:
                connections.close_all()
            return samples
        with ThreadPoolExecutor(8) as pool:
            rows = [row for batch in pool.map(worker, range(8)) for row in batch]
        times = sorted(t for t, code in rows)
        errors = sum(code != 200 for t, code in rows)
        print(f'Catalog benchmark: n={len(rows)} workers=8 median={median(times):.1f}ms p95={times[151]:.1f}ms errors={errors}')
        self.assertEqual(errors, 0)
        self.assertEqual(Product.objects.filter(stock=4).count(), 60)


class SitemapTests(TransactionTestCase):
    def test_public_catalog_only(self):
        from blogs.models import Post
        from django.contrib.auth.models import User
        category = Category.objects.create(name='Clay')
        author = User.objects.create(username='author')
        for public in [True, False]:
            slug = 'shown' if public else 'private'
            Product.objects.create(name=slug, slug=slug, price=10, stock=1, category=category, is_available=public)
            Post.objects.create(title=slug, slug=slug, author=author, status='published' if public else 'draft')
        with self.assertNumQueries(2):
            response = self.client.get('/api/catalog-sitemap.xml')
        self.assertContains(response, '/product/shown')
        self.assertContains(response, '/blogs/shown')
        self.assertNotContains(response, 'private')
