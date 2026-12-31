from xml.etree.ElementTree import Element, SubElement, tostring
from django.http import HttpResponse
from django.views.decorators.http import require_safe
from products.models import Product
from blogs.models import Post


@require_safe
def catalog_sitemap(request):
    root = Element('urlset', xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
    for section, queryset in (
        ('product', Product.objects.filter(is_available=True)),
        ('blogs', Post.objects.filter(status='published')),
    ):
        for slug in queryset.exclude(slug='').order_by('slug').values_list('slug', flat=True):
            SubElement(SubElement(root, 'url'), 'loc').text = f'https://www.funwithartstudio.com/{section}/{slug}'
    response = HttpResponse(tostring(root, encoding='utf-8', xml_declaration=True), content_type='application/xml')
    response['Cache-Control'] = 'public, max-age=600'
    return response
