class ClassroomFormPage {
  constructor(page) {
    this.page = page;
    this.nameInput = page.getByLabel('Classroom Name');
    this.studentSearchInput = page.getByRole('textbox', { name: 'Search and Add Student' });
    this.submitButton = page.getByRole('button', { name: /Create Classroom|Update Classroom/ });
    this.cancelButton = page.getByRole('button', { name: 'Cancel' });
  }

  async fillName(name) {
    await this.nameInput.fill(name);
  }

  async addFirstAvailableStudent() {
    await this.studentSearchInput.click();
    await this.studentSearchInput.press('ArrowDown');
    const firstOption = this.page.getByRole('option').first();
    const label = (await firstOption.innerText()).trim();
    await firstOption.click();
    return label.split(' - ')[0];
  }

  studentListItem(studentName) {
    return this.page.locator('.MuiListItem-root').filter({ has: this.page.getByText(studentName, { exact: true }) });
  }

  async removeStudent(studentName) {
    await this.studentListItem(studentName).getByRole('button', { name: 'Remove student' }).click();
  }

  async submit() {
    await this.submitButton.click();
  }
}

module.exports = { ClassroomFormPage };
