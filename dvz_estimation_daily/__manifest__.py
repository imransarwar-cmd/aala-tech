{
    'name':'DVZ Estimation • Daily Updates and Workload',
    'author':'DigitalVizta', 'website':'https://digitalvizta.net',
    'license':'LGPL-3', 'version':'19.0.1.0.0',
    'depends':['dvz_estimation_base','web'],
    'data':['security.xml','ir.model.access.csv','views.xml'],
    'assets':{'web.assets_backend':['dvz_estimation_daily/static/src/overview.js','dvz_estimation_daily/static/src/overview.xml']},
    'installable':True,
}
