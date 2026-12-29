import subprocess,re,time
from ..config import DOWNLOADS
from ..repositories.jobs import update

def build_command(job,folder):
    fmt=job['format']; h=job['quality']
    args=['yt-dlp','--ignore-config','--no-playlist','--newline','--no-colors','--restrict-filenames','--js-runtimes','deno','--socket-timeout','30','--retries','3','-o',str(folder/'%(title).120B-%(id)s.%(ext)s')]
    if fmt=='mp3': args+=['-x','--audio-format','mp3','--audio-quality','0']
    else:
        audio='m4a' if fmt=='mp4' else 'webm'
        args+=['-f',f'bv[height<={h}][ext={fmt}]+ba[ext={audio}]/b[height<={h}][ext={fmt}]','--merge-output-format',fmt]
    return args+['--',job['url']]

def download(job):
    key=job['id']; folder=DOWNLOADS/str(key); folder.mkdir(exist_ok=True,parents=True)
    last=''; progress=0; tick=0
    with subprocess.Popen(build_command(job,folder),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace') as p:
        try:
            for line in p.stdout:
                last=line.strip(); m=re.search(r'\[download\]\s+(\d+(?:\.\d+)?)%',last)
                if m: progress=min(99,float(m.group(1)))
                if time.monotonic()-tick>=1:
                    update(key,'running',progress,last); tick=time.monotonic()
            if p.wait(): raise RuntimeError(last or 'yt-dlp falhou')
        finally:
            if p.poll() is None: p.kill(); p.wait()
    files=list(folder.glob('*.'+job['format']))
    if not files: raise RuntimeError('Arquivo final não encontrado')
    update(key,'done',100,'Concluído',files[0].name)
