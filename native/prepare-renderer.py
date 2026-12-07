import argparse
from pathlib import Path
import subprocess

REVISION='1c03474e9ec9766a72a29d7ceb67115ea25ec10d'
REPOSITORY='https://github.com/CaptSilver/wallpaper-scene-renderer.git'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    directory=args.directory.resolve()
    if directory.exists() and any(directory.iterdir()):
        parser.error('Choose an empty directory.')
    directory.mkdir(parents=True,exist_ok=True)
    def git(*args):subprocess.run(['git','-C',str(directory),*args],check=True)
    git('init')
    git('remote','add','origin',REPOSITORY)
    git('fetch','--depth','1','origin',REVISION)
    git('checkout','--detach','FETCH_HEAD')
    git('submodule','update','--init','--recursive','--depth','1')
    git('apply',str(Path(__file__).parent/'renderer.patch'))


if __name__=='__main__':main()
