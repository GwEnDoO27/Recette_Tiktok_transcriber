import uvicorn

if __name__ == '__main__':
    uvicorn.run('main:create_app', factory=True, host='localhost', port=8001, log_level='info')
